"""
Fase 3: detección de órdenes atípicas con Isolation Forest.

Cada orden se describe con cinco variables: su monto, qué tan lejos está de
la mediana de su catálogo en el año, cuántas órdenes emitió la misma entidad
al mismo proveedor en el mismo catálogo ese día, el monto que suman esas
órdenes y la participación del proveedor en el gasto de la entidad. Isolation
Forest separa con pocos cortes las órdenes que se apartan del resto en alguna
combinación de esas variables, sin necesitar ejemplos etiquetados de compras
irregulares, que no existen en los datos abiertos.
"""

import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from sklearn.ensemble import IsolationForest

from src.configuracion import (
    CONTAMINACION_ANOMALIAS,
    MIN_ORDENES_REFERENCIA,
    N_ARBOLES_ANOMALIAS,
    SEMILLA,
)
from src.graficos import COLOR_SERIE_1, COLOR_TEXTO_SUAVE, crear_figura, titular
from src.validacion import validar_columnas

COLUMNAS_ENTRADA = [
    "Orden", "Total", "Catalogo", "Anio", "Fecha_Formalizacion", "RUC_Entidad",
    "RUC_Proveedor", "Participacion_Proveedor_Entidad", "Par_Evaluable",
]

VARIABLES_MODELO = [
    "Log_Total",
    "Desviacion_Mediana_Catalogo",
    "Ordenes_Mismo_Dia",
    "Log_Monto_Mismo_Dia",
    "Participacion_Modelo",
]

# Motivo que se informa según la variable más extrema de cada orden atípica,
# con un rótulo para cada cola de la distribución (valor alto, valor bajo)
MOTIVOS = {
    "Log_Total"                       : ("MONTO MUY ALTO", "MONTO MUY BAJO"),
    "Desviacion_Mediana_Catalogo"     : ("MONTO ALTO PARA SU CATALOGO", "MONTO BAJO PARA SU CATALOGO"),
    "Ordenes_Mismo_Dia"               : ("MUCHAS ORDENES EL MISMO DIA", "MUCHAS ORDENES EL MISMO DIA"),
    "Log_Monto_Mismo_Dia"             : ("MONTO DIARIO ALTO CON UN PROVEEDOR", "MONTO DIARIO BAJO CON UN PROVEEDOR"),
    "Participacion_Modelo"            : ("PROVEEDOR DOMINANTE EN LA ENTIDAD", "PROVEEDOR MARGINAL EN LA ENTIDAD"),
}

def construir_variables(df: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula las variables del modelo para cada orden.

    - Desviacion_Mediana_Catalogo: log del monto menos log de la mediana de su
      catálogo en el año. Un valor de 2.3 indica un monto 10 veces mayor que
      el habitual. Los grupos con menos de MIN_ORDENES_REFERENCIA órdenes usan
      la mediana del catálogo en todo el periodo.
    - Ordenes_Mismo_Dia y Log_Monto_Mismo_Dia: órdenes de la misma entidad al
      mismo proveedor y catálogo en el mismo día. Varias órdenes pequeñas el
      mismo día pueden ser entregas separadas, pero también una compra
      dividida.

    Las medianas y conteos usan groupby().transform(), que devuelve el valor
    del grupo alineado con cada fila sin un merge que copie la tabla.

    Args:
        df: Órdenes con la participación del proveedor en la entidad.

    Returns:
        El dataset con las columnas de VARIABLES_MODELO.
    """
    df["Log_Total"] = np.log1p(df["Total"].clip(lower=0))

    grupo_anual = df.groupby(["Catalogo", "Anio"], observed=True)["Log_Total"]
    mediana_anual = grupo_anual.transform("median").where(grupo_anual.transform("size") >= MIN_ORDENES_REFERENCIA)
    mediana_total = df.groupby("Catalogo", observed=True)["Log_Total"].transform("median")
    df["Desviacion_Mediana_Catalogo"] = (df["Log_Total"] - mediana_anual.fillna(mediana_total)).round(4)

    dia = df["Fecha_Formalizacion"].dt.normalize()
    mismo_dia = df.groupby([df["RUC_Entidad"], df["RUC_Proveedor"], df["Catalogo"], dia], observed=True)["Total"]
    df["Ordenes_Mismo_Dia"] = mismo_dia.transform("size").astype(int)
    df["Log_Monto_Mismo_Dia"] = np.log1p(mismo_dia.transform("sum").clip(lower=0))
    return df


def asignar_motivos(X: pd.DataFrame, es_anomalia: np.ndarray) -> pd.Series:
    """
    Asigna a cada orden atípica la variable en la que más se aparta.

    Las variables tienen distribuciones muy distintas (un conteo que casi
    siempre vale 1, un logaritmo de montos, una proporción entre 0 y 1), así
    que un z-score no las hace comparables. Se usa el percentil de cada valor
    dentro de su variable: la más extrema es la que más se aleja de 0.5. Los
    empates reciben el percentil promedio, por lo que un valor muy repetido
    (como una sola orden en el día) nunca parece extremo.

    Args:
        X: Variables del modelo.
        es_anomalia: Marca de anomalía de cada orden.

    Returns:
        El motivo de cada orden atípica y NaN en las demás.
    """
    percentiles = X.rank(pct=True, method="average")
    variable_extrema = (percentiles - 0.5).abs().idxmax(axis=1)

    cola_alta = pd.Series(
        percentiles.to_numpy()[np.arange(len(X)), X.columns.get_indexer(variable_extrema)] >= 0.5,
        index=X.index,
    )
    motivo_alto = variable_extrema.map({variable: rotulos[0] for variable, rotulos in MOTIVOS.items()})
    motivo_bajo = variable_extrema.map({variable: rotulos[1] for variable, rotulos in MOTIVOS.items()})
    return motivo_alto.where(cola_alta, motivo_bajo).where(es_anomalia)


def graficar_anomalias(resumen: pd.DataFrame, total_ordenes: int) -> Figure:
    """
    Dibuja cuántas órdenes atípicas hay por motivo.

    Una dispersión de dos variables no muestra bien un modelo que usa cinco:
    la mayoría de órdenes atípicas lo son por una combinación que no se ve en
    ningún plano. Las barras por motivo dicen qué tipo de rareza domina.

    Args:
        resumen: Órdenes atípicas por motivo.
        total_ordenes: Número total de órdenes, para el subtítulo.

    Returns:
        La figura.
    """
    datos = resumen.sort_values("Ordenes")
    figura, ejes = crear_figura(10, 5)
    barras = ejes.barh(datos["Motivo_Anomalia"].astype(str), datos["Ordenes"], color=COLOR_SERIE_1, height=0.65)
    ejes.bar_label(barras, labels=[f"{valor:,}" for valor in datos["Ordenes"]], padding=4,
                   fontsize=9, color=COLOR_TEXTO_SUAVE)
    ejes.grid(False, axis="y")
    ejes.set_xlabel("Órdenes atípicas", color=COLOR_TEXTO_SUAVE)
    ejes.margins(x=0.12)
    titular(
        ejes,
        "Órdenes atípicas por motivo",
        f"{resumen['Ordenes'].sum():,} de {total_ordenes:,} órdenes. El motivo es la variable en la que más se aparta cada una.",
    )
    return figura


def ejecutar_deteccion_anomalias(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, Figure]:
    """
    Ejecuta la Fase 3.

    Isolation Forest entrena cada árbol con una submuestra de 256 órdenes
    (max_samples="auto"), así que el tiempo de entrenamiento no depende del
    número de órdenes.

    Args:
        df: Órdenes con la participación del proveedor en la entidad.

    Returns:
        El dataset con Es_Anomalia, Puntaje_Anomalia y Motivo_Anomalia, el
        resumen por motivo y la figura de órdenes atípicas por motivo.

    Raises:
        ErrorValidacionDatos: Si faltan columnas de entrada.
    """
    print("\nFASE 3: órdenes atípicas (Isolation Forest)")
    validar_columnas(df, COLUMNAS_ENTRADA, "Anomalías")

    df = construir_variables(df)

    # En un par entidad-catálogo con pocas órdenes la participación vale 1 o
    # 0.5 por construcción (con una o dos órdenes) y no indica dependencia. En
    # esos pares se usa la mediana, un valor neutro que no pesa en el modelo.
    participacion = df["Participacion_Proveedor_Entidad"]
    df["Participacion_Modelo"] = participacion.where(
        df["Par_Evaluable"] == 1, participacion[df["Par_Evaluable"] == 1].median()
    )
    X = df[VARIABLES_MODELO].fillna(0)

    modelo = IsolationForest(
        n_estimators=N_ARBOLES_ANOMALIAS,
        contamination=CONTAMINACION_ANOMALIAS,
        random_state=SEMILLA,
        n_jobs=-1,
    )
    es_anomalia = modelo.fit_predict(X) == -1

    # score_samples es mayor cuanto más normal es la orden; se invierte para
    # que un puntaje mayor indique una orden más atípica
    df["Puntaje_Anomalia"] = (-modelo.score_samples(X)).round(4)
    df["Es_Anomalia"] = es_anomalia.astype(int)
    df["Motivo_Anomalia"] = asignar_motivos(X, es_anomalia).astype("category")

    atipicas = df[df["Es_Anomalia"] == 1]
    resumen = (
        atipicas.groupby("Motivo_Anomalia", observed=True)
        .agg(Ordenes=("Orden", "size"), Monto=("Total", "sum"), Puntaje_Medio=("Puntaje_Anomalia", "mean"))
        .sort_values("Ordenes", ascending=False)
        .reset_index()
    )
    resumen["Porcentaje_Ordenes_Atipicas"] = resumen["Ordenes"] / len(atipicas)

    print(
        f"   Órdenes atípicas: {len(atipicas):,} ({len(atipicas) / len(df):.1%}), "
        f"con el {atipicas['Total'].sum() / df['Total'].sum():.1%} del monto"
    )
    for fila in resumen.itertuples():
        print(f"      {fila.Motivo_Anomalia}: {fila.Ordenes:,}")
    return df, resumen.round(4), graficar_anomalias(resumen, len(df))
