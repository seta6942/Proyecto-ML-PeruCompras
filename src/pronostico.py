"""
Fase 4: pronóstico de la demanda mensual por catálogo.

Arma una serie mensual de monto comprado por catálogo, entrena un modelo
XGBoost global (un solo modelo para todas las series) con rezagos y
estacionalidad, y lo compara con tres reglas simples sobre los últimos 12
meses con validación de origen móvil: en cada mes se entrena solo con los
meses anteriores y se pronostica el siguiente.

Las compras públicas tienen una estacionalidad marcada: en enero casi no hay
órdenes porque el presupuesto del año recién se habilita, y el gasto sube en
los últimos meses para ejecutar el presupuesto. Una regla que repite el
mismo mes del año anterior ya capta buena parte de ese patrón, así que el
modelo solo aporta si la supera.
"""

import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from xgboost import XGBRegressor

from src.configuracion import (
    CATALOGO_OTROS,
    HIPERPARAMETROS_PRONOSTICO,
    HORIZONTE_FUTURO,
    MESES_EVALUACION,
    MIN_MESES_HISTORIA,
    REZAGOS,
    SEMILLA,
    VENTANAS_MEDIA,
)
from src.graficos import (
    COLOR_REFERENCIA,
    COLOR_SERIE_1,
    COLOR_SERIE_2,
    COLOR_TEXTO_SUAVE,
    crear_figura,
    titular,
)
from src.validacion import validar_columnas

COLUMNAS_ENTRADA = ["Catalogo", "Fecha_Formalizacion", "Total", "Periodo"]

MODELO_XGB        = "XGBoost global"
MODELO_ESTACIONAL = "Mismo mes del año anterior"
MODELO_INGENUO    = "Mes anterior"
MODELO_MEDIA      = "Media de los últimos 3 meses"

# Cuantiles del error en la evaluación que forman el intervalo del pronóstico
CUANTILES_INTERVALO = (0.10, 0.90)


# Series y variables

def seleccionar_catalogos(df: pd.DataFrame) -> pd.Series:
    """
    Asigna cada orden a una serie: su catálogo o el grupo de otros catálogos.

    Un catálogo tiene serie propia si compró en al menos MIN_MESES_HISTORIA
    meses y sigue activo en el último año. Los catálogos nuevos o cerrados se
    suman en CATALOGO_OTROS: así una nueva edición de un acuerdo que cambia de
    nombre no deja una serie cortada, y el total pronosticado cuadra con el
    total comprado.

    Args:
        df: Órdenes con Catalogo y Fecha_Formalizacion.

    Returns:
        La serie de cada orden.
    """
    periodo = df["Fecha_Formalizacion"].dt.to_period("M")
    ultimo = periodo.max()
    actividad = pd.DataFrame({"Catalogo": df["Catalogo"].astype(object), "Periodo": periodo}).groupby("Catalogo")["Periodo"].agg(["nunique", "max"])

    con_serie = actividad.index[
        (actividad["nunique"] >= MIN_MESES_HISTORIA) & (actividad["max"] > ultimo - 12)
    ]
    catalogo = df["Catalogo"].astype(object)
    return catalogo.where(catalogo.isin(con_serie), CATALOGO_OTROS)


def construir_panel(df: pd.DataFrame) -> pd.DataFrame:
    """
    Construye el panel mensual: una fila por serie y mes, con meses sin
    compras en cero.

    Args:
        df: Órdenes.

    Returns:
        Panel con Serie, Periodo (period[M]), Monto y Y = log(1 + Monto).
    """
    series = seleccionar_catalogos(df)
    periodo = df["Fecha_Formalizacion"].dt.to_period("M")
    monto = df["Total"].groupby([series, periodo]).sum()
    monto.index.names = ["Serie", "Periodo"]

    # Rejilla completa serie x mes: un mes sin órdenes es demanda cero, no un
    # dato faltante, y los rezagos deben contar meses calendario
    meses = pd.period_range(periodo.min(), periodo.max(), freq="M")
    rejilla = pd.MultiIndex.from_product([sorted(series.unique()), meses], names=["Serie", "Periodo"])
    panel = monto.reindex(rejilla, fill_value=0.0).rename("Monto").reset_index()
    panel["Y"] = np.log1p(panel["Monto"])
    return panel


def agregar_variables(panel: pd.DataFrame) -> pd.DataFrame:
    """
    Agrega rezagos, medias móviles y calendario a cada fila del panel.

    Todas las variables de un mes se calculan con meses anteriores (shift),
    así que el modelo nunca ve el valor que debe pronosticar.

    Args:
        panel: Panel ordenado por serie y periodo, con Y.

    Returns:
        El panel con las variables del modelo.
    """
    panel = panel.sort_values(["Serie", "Periodo"]).reset_index(drop=True)
    por_serie = panel.groupby("Serie")["Y"]

    for rezago in REZAGOS:
        panel[f"Rezago_{rezago}"] = por_serie.shift(rezago)
    anterior = por_serie.shift(1)
    for ventana in VENTANAS_MEDIA:
        panel[f"Media_{ventana}"] = anterior.groupby(panel["Serie"]).transform(lambda s: s.rolling(ventana).mean())

    panel["Mes_Num"] = panel["Periodo"].dt.month
    # Meses transcurridos desde el inicio, con aritmética entera de periodos
    meses = panel["Periodo"].dt.year * 12 + panel["Periodo"].dt.month
    panel["Tendencia"] = meses - meses.min()
    return panel


def matriz_modelo(panel: pd.DataFrame, series: list[str]) -> pd.DataFrame:
    """
    Arma la matriz de variables, con una columna indicadora por serie.

    Con una sola regresión para todos los catálogos, la indicadora permite
    que el modelo aprenda el nivel de cada uno mientras comparte entre series
    el patrón estacional, que con 59 meses por serie sería difícil de
    estimar por separado.

    Args:
        panel: Panel con variables.
        series: Todas las series, para que la matriz tenga siempre las
            mismas columnas aunque el panel sea un subconjunto.

    Returns:
        La matriz de variables.
    """
    variables = [f"Rezago_{r}" for r in REZAGOS] + [f"Media_{v}" for v in VENTANAS_MEDIA] + ["Mes_Num", "Tendencia"]
    indicadoras = pd.get_dummies(pd.Categorical(panel["Serie"], categories=series), prefix="Serie").set_index(panel.index)
    return pd.concat([panel[variables], indicadoras.astype(float)], axis=1)


def crear_modelo() -> XGBRegressor:
    """Crea el regresor XGBoost con los hiperparámetros de la configuración."""
    return XGBRegressor(**HIPERPARAMETROS_PRONOSTICO, random_state=SEMILLA, n_jobs=-1)


# Evaluación con origen móvil

def pronosticar_reglas(fila: pd.DataFrame) -> dict[str, pd.Series]:
    """
    Calcula los pronósticos de las reglas simples (en escala logarítmica).

    Args:
        fila: Filas del panel con sus rezagos.

    Returns:
        El pronóstico de cada regla.
    """
    return {
        MODELO_ESTACIONAL: fila["Rezago_12"],
        MODELO_INGENUO: fila["Rezago_1"],
        MODELO_MEDIA: fila["Media_3"],
    }


def evaluar_origen_movil(panel: pd.DataFrame, series: list[str]) -> pd.DataFrame:
    """
    Evalúa el modelo y las reglas con validación de origen móvil.

    Para cada uno de los últimos MESES_EVALUACION meses se entrena XGBoost con
    los meses anteriores (descartando las filas sin rezago de 12 meses) y se
    pronostica ese mes. Son 12 entrenamientos sobre pocas centenas de filas,
    lo que toma unos segundos.

    Args:
        panel: Panel con variables.
        series: Lista de series.

    Returns:
        Una fila por serie y mes evaluado, con el monto real y el pronóstico
        de cada modelo en soles.
    """
    origenes = sorted(panel["Periodo"].unique())[-MESES_EVALUACION:]
    completo = panel.dropna(subset=[f"Rezago_{max(REZAGOS)}"])
    resultados = []

    for origen in origenes:
        entrenamiento = completo[completo["Periodo"] < origen]
        prueba = completo[completo["Periodo"] == origen]

        modelo = crear_modelo()
        modelo.fit(matriz_modelo(entrenamiento, series), entrenamiento["Y"])

        pronosticos = {MODELO_XGB: pd.Series(modelo.predict(matriz_modelo(prueba, series)), index=prueba.index)}
        pronosticos.update(pronosticar_reglas(prueba))

        resultado = prueba[["Serie", "Periodo", "Monto"]].copy()
        for nombre, valores in pronosticos.items():
            resultado[nombre] = np.clip(np.expm1(valores.astype(float)), 0, None)
        resultados.append(resultado)

    return pd.concat(resultados, ignore_index=True)


def calcular_metricas(evaluacion: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula el error de cada modelo por catálogo y en el total mensual.

    WAPE (error absoluto ponderado) es la suma de errores absolutos entre la
    suma del monto real. Se mantiene estable en los meses con monto cercano a
    cero, como enero, donde el MAPE se dispara.

    Args:
        evaluacion: Resultado de evaluar_origen_movil.

    Returns:
        Una fila por modelo y nivel (por catálogo y total), con WAPE y MAE.
    """
    modelos = [MODELO_XGB, MODELO_ESTACIONAL, MODELO_INGENUO, MODELO_MEDIA]
    total = evaluacion.groupby("Periodo")[["Monto"] + modelos].sum()
    filas = []

    for nivel, tabla in [("Por catálogo", evaluacion), ("Total mensual", total)]:
        for modelo in modelos:
            error = (tabla[modelo] - tabla["Monto"]).abs()
            filas.append({
                "Modelo": modelo,
                "Nivel": nivel,
                "WAPE": round(error.sum() / tabla["Monto"].sum(), 4),
                "MAE": round(error.mean(), 2),
                "Meses_Evaluados": evaluacion["Periodo"].nunique(),
            })
    return pd.DataFrame(filas)


# Pronóstico futuro

def pronosticar_futuro(panel: pd.DataFrame, series: list[str]) -> pd.DataFrame:
    """
    Pronostica los próximos HORIZONTE_FUTURO meses de forma recursiva.

    El modelo se entrena con toda la historia. Para el segundo mes en
    adelante, el rezago de un mes es el pronóstico del mes anterior: el error
    se acumula con el horizonte, por eso el intervalo se ensancha.

    Args:
        panel: Panel con la historia observada (Serie, Periodo, Monto, Y).
        series: Lista de series.

    Returns:
        Una fila por serie y mes futuro con el pronóstico de XGBoost y el de
        la regla estacional, en soles.
    """
    historia = agregar_variables(panel[["Serie", "Periodo", "Monto", "Y"]])
    completo = historia.dropna(subset=[f"Rezago_{max(REZAGOS)}"])
    modelo = crear_modelo()
    modelo.fit(matriz_modelo(completo, series), completo["Y"])

    extendido = panel[["Serie", "Periodo", "Y"]].copy()
    ultimo = extendido["Periodo"].max()
    futuros = []

    for paso in range(1, HORIZONTE_FUTURO + 1):
        mes = ultimo + paso
        nuevas = pd.DataFrame({"Serie": series, "Periodo": mes, "Y": np.nan})
        extendido = pd.concat([extendido, nuevas], ignore_index=True)

        variables = agregar_variables(extendido)
        fila = variables[variables["Periodo"] == mes]
        prediccion = modelo.predict(matriz_modelo(fila, series))

        # El pronóstico queda como dato para calcular los rezagos del mes siguiente
        es_mes = extendido["Periodo"] == mes
        extendido.loc[es_mes, "Y"] = extendido.loc[es_mes, "Serie"].map(dict(zip(fila["Serie"], prediccion)))
        futuros.append(pd.DataFrame({
            "Serie": fila["Serie"].to_numpy(),
            "Periodo": mes,
            "Horizonte": paso,
            MODELO_XGB: np.clip(np.expm1(prediccion.astype(float)), 0, None),
            MODELO_ESTACIONAL: np.expm1(fila["Rezago_12"].to_numpy()),
        }))

    return pd.concat(futuros, ignore_index=True)


def cuantiles_error(real: pd.Series, pronostico: pd.Series, grupo: pd.Series | None = None) -> pd.DataFrame:
    """
    Calcula los cuantiles del error logarítmico del pronóstico a un mes.

    Args:
        real: Monto real en la evaluación.
        pronostico: Pronóstico del modelo en la evaluación.
        grupo: Serie de cada fila, o None para un solo grupo.

    Returns:
        Una fila por grupo con los cuantiles de CUANTILES_INTERVALO.
    """
    error_log = np.log1p(real) - np.log1p(pronostico)
    grupo = pd.Series("TOTAL", index=real.index) if grupo is None else grupo
    return error_log.groupby(grupo).quantile(list(CUANTILES_INTERVALO)).unstack()


def agregar_intervalo(futuro: pd.DataFrame, cuantiles: pd.DataFrame, columna_grupo: str | None = None) -> pd.DataFrame:
    """
    Agrega un intervalo empírico al pronóstico de XGBoost.

    El intervalo aplica al pronóstico los cuantiles 10% y 90% del error
    logarítmico (log del real menos log del pronóstico) que tuvo el modelo en
    la evaluación. No supone una distribución del error, pero sale de solo 12
    meses y refleja el error a un mes: para horizontes mayores es optimista.

    Args:
        futuro: Pronóstico futuro.
        cuantiles: Cuantiles del error por grupo, de cuantiles_error.
        columna_grupo: Columna de futuro que identifica el grupo, o None si
            hay un solo grupo.

    Returns:
        El pronóstico con Pronostico_Inferior y Pronostico_Superior.
    """
    if columna_grupo is None:
        inferior = cuantiles[CUANTILES_INTERVALO[0]].iloc[0]
        superior = cuantiles[CUANTILES_INTERVALO[1]].iloc[0]
    else:
        inferior = futuro[columna_grupo].map(cuantiles[CUANTILES_INTERVALO[0]])
        superior = futuro[columna_grupo].map(cuantiles[CUANTILES_INTERVALO[1]])

    base = np.log1p(futuro[MODELO_XGB].astype(float))
    futuro["Pronostico_Inferior"] = np.clip(np.expm1(base + inferior), 0, None)
    futuro["Pronostico_Superior"] = np.expm1(base + superior)
    return futuro


def armar_tabla_pronostico(
    panel: pd.DataFrame,
    evaluacion: pd.DataFrame,
    futuro: pd.DataFrame,
    nombres: dict[str, str],
) -> pd.DataFrame:
    """
    Une historia, evaluación y pronóstico futuro en una sola tabla.

    Args:
        panel: Panel con la historia.
        evaluacion: Resultado de la evaluación con origen móvil.
        futuro: Pronóstico futuro con intervalo.
        nombres: Nombre con tildes de cada catálogo.

    Returns:
        Una fila por serie y mes con Tipo ("Historia", "Evaluación" o
        "Futuro"), monto real y pronósticos.
    """
    historia = panel[["Serie", "Periodo", "Monto"]].rename(columns={"Monto": "Monto_Real"})
    evaluados = evaluacion[["Serie", "Periodo", MODELO_XGB, MODELO_ESTACIONAL]]
    tabla = historia.merge(evaluados, on=["Serie", "Periodo"], how="left")
    tabla["Tipo"] = np.where(tabla[MODELO_XGB].notna(), "Evaluación", "Historia")

    futuro = futuro.assign(Tipo="Futuro", Monto_Real=np.nan)
    tabla = pd.concat([tabla, futuro], ignore_index=True)

    tabla = tabla.rename(columns={
        "Serie": "Catalogo", MODELO_XGB: "Pronostico_Modelo", MODELO_ESTACIONAL: "Pronostico_Estacional",
    })
    tabla["Catalogo_Nombre"] = tabla["Catalogo"].map(nombres).fillna(tabla["Catalogo"])
    tabla["Fecha"] = tabla["Periodo"].dt.to_timestamp()
    tabla["Periodo"] = tabla["Periodo"].dt.strftime("%Y%m")
    columnas = [
        "Catalogo", "Catalogo_Nombre", "Periodo", "Fecha", "Tipo", "Horizonte", "Monto_Real",
        "Pronostico_Modelo", "Pronostico_Inferior", "Pronostico_Superior", "Pronostico_Estacional",
    ]
    return tabla[columnas].sort_values(["Catalogo", "Fecha"]).round(2).reset_index(drop=True)


def resumir_total(tabla: pd.DataFrame, evaluacion: pd.DataFrame) -> pd.DataFrame:
    """
    Suma el pronóstico de todos los catálogos por mes y le calcula su propio
    intervalo.

    Sumar los intervalos de cada catálogo daría un intervalo demasiado ancho:
    los errores de catálogos distintos se compensan en parte, y por eso el
    total se pronostica mejor que cada catálogo. El intervalo del total sale
    del error del total en la evaluación.

    Args:
        tabla: Tabla de pronóstico por catálogo.
        evaluacion: Resultado de la evaluación con origen móvil.

    Returns:
        Una fila por mes con monto real, pronósticos e intervalo del total.
    """
    columnas = ["Monto_Real", "Pronostico_Modelo", "Pronostico_Estacional"]
    total = tabla.groupby(["Periodo", "Fecha", "Tipo"])[columnas].sum(min_count=1).reset_index()

    por_mes = evaluacion.groupby("Periodo")[["Monto", MODELO_XGB]].sum()
    cuantiles = cuantiles_error(por_mes["Monto"], por_mes[MODELO_XGB])
    futuro = total["Tipo"] == "Futuro"
    intervalo = agregar_intervalo(
        total.loc[futuro, ["Pronostico_Modelo"]].rename(columns={"Pronostico_Modelo": MODELO_XGB}), cuantiles,
    )
    total.loc[futuro, "Pronostico_Inferior"] = intervalo["Pronostico_Inferior"]
    total.loc[futuro, "Pronostico_Superior"] = intervalo["Pronostico_Superior"]
    return total.sort_values("Fecha").round(2).reset_index(drop=True)


def graficar_pronostico(total: pd.DataFrame) -> Figure:
    """
    Dibuja el total mensual comprado, el pronóstico evaluado y el futuro.

    Args:
        total: Pronóstico del total mensual.

    Returns:
        La figura.
    """
    datos = total.set_index("Fecha")[["Monto_Real", "Pronostico_Modelo", "Pronostico_Inferior", "Pronostico_Superior"]] / 1e6
    futuro = datos[total.set_index("Fecha")["Tipo"] == "Futuro"]

    figura, ejes = crear_figura(11, 5.5)
    ejes.plot(datos.index, datos["Monto_Real"], color=COLOR_SERIE_1, linewidth=2, label="Monto comprado")
    ejes.plot(datos.index, datos["Pronostico_Modelo"], color=COLOR_SERIE_2, linewidth=2, linestyle="--",
              marker="o", markersize=4, label="Pronóstico XGBoost a un mes (evaluación) y futuro")
    ejes.fill_between(futuro.index, futuro["Pronostico_Inferior"], futuro["Pronostico_Superior"],
                      color=COLOR_SERIE_2, alpha=0.15, linewidth=0, label="Intervalo con los cuantiles 10% y 90% del error")
    ejes.axvline(futuro.index.min(), color=COLOR_REFERENCIA, linewidth=1, linestyle=":")
    ejes.set_ylabel("Millones de soles", color=COLOR_TEXTO_SUAVE)
    ejes.legend(frameon=False, loc="upper left", fontsize=9)
    titular(
        ejes,
        "Demanda mensual por Catálogos Electrónicos",
        "Suma de todos los catálogos. La línea punteada vertical separa los datos del pronóstico.",
    )
    return figura


def ejecutar_pronostico(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Figure]:
    """
    Ejecuta la Fase 4.

    Args:
        df: Órdenes consolidadas.

    Returns:
        La tabla de pronóstico por catálogo (historia, evaluación y futuro),
        la del total mensual, las métricas de error de cada modelo y la
        figura del total.

    Raises:
        ErrorValidacionDatos: Si faltan columnas de entrada.
    """
    print("\nFASE 4: pronóstico de la demanda mensual")
    validar_columnas(df, COLUMNAS_ENTRADA, "Pronóstico")

    panel = construir_panel(df)
    series = sorted(panel["Serie"].unique())
    print(f"   Series: {len(series)} ({len(series) - 1} catálogos y el grupo {CATALOGO_OTROS}), {panel['Periodo'].nunique()} meses")

    evaluacion = evaluar_origen_movil(agregar_variables(panel), series)
    metricas = calcular_metricas(evaluacion)
    for fila in metricas[metricas["Nivel"] == "Total mensual"].itertuples():
        print(f"   WAPE del total mensual, {fila.Modelo}: {fila.WAPE:.1%}")

    cuantiles = cuantiles_error(evaluacion["Monto"], evaluacion[MODELO_XGB], evaluacion["Serie"])
    futuro = agregar_intervalo(pronosticar_futuro(panel, series), cuantiles, "Serie")
    nombres = df[["Catalogo", "Catalogo_Nombre"]].drop_duplicates("Catalogo").astype(object).set_index("Catalogo")["Catalogo_Nombre"]
    tabla = armar_tabla_pronostico(panel, evaluacion, futuro, nombres.to_dict())
    total = resumir_total(tabla, evaluacion)

    proximo = total[total["Tipo"] == "Futuro"].iloc[0]
    print(
        f"   Pronóstico del total para {proximo['Periodo']}: S/ {proximo['Pronostico_Modelo'] / 1e6:,.1f} millones "
        f"(entre {proximo['Pronostico_Inferior'] / 1e6:,.1f} y {proximo['Pronostico_Superior'] / 1e6:,.1f})"
    )
    return tabla, total, metricas, graficar_pronostico(total)
