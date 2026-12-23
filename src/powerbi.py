"""
Fase 5: modelo estrella para Power BI.

Separa el dataset en una tabla de hechos (una orden por fila) y cuatro
dimensiones: entidad, proveedor, catálogo y departamento. Con esta
estructura los filtros del dashboard se propagan por relaciones uno a muchos
y las medidas DAX trabajan sobre una sola tabla de montos. Los resúmenes de
las fases (concentración anual, dependencia, pronóstico) van como tablas
aparte, porque su granularidad no es la orden.

Ninguna tabla lleva el nombre ni el RUC de un proveedor persona natural: los
proveedores se identifican con Proveedor_ID y Proveedor_Rotulo.
"""

import pandas as pd

from src.configuracion import (
    CATALOGO_OTROS,
    CATALOGOS_CORTOS,
    CELDAS_MAPA,
    CODIGOS_DEPARTAMENTOS,
    COORDENADAS_DEPARTAMENTOS,
    MACRORREGIONES,
    PATRON_ID_ORDEN,
    REGION_NO_DETERMINADA,
)
from src.validacion import ErrorValidacionDatos, validar_columnas, validar_llaves

COLUMNAS_HECHOS = [
    # Identificación (ID_Orden_Compra arma el enlace al PDF en Power BI)
    "Orden", "ID_Orden_Compra", "Codigo_Acuerdo", "Tipo_Procedimiento", "Estado_Orden",
    # Llaves hacia las dimensiones y el calendario. El departamento de la
    # entidad llega por Dim_Entidad, que se relaciona con Dim_Region
    "Fecha", "RUC_Entidad", "Proveedor_ID", "Catalogo", "Region_Proveedor",
    # Montos en soles
    "Sub_Total", "IGV", "Total",
    # Métricas por orden
    "Compra_Local", "Dias_Hasta_Ultimo_Estado", "Participacion_Proveedor_Entidad",
    "Par_Evaluable", "Proveedor_Dominante", "Ordenes_Mismo_Dia", "Desviacion_Mediana_Catalogo",
    # Resultados de Isolation Forest
    "Es_Anomalia", "Puntaje_Anomalia", "Motivo_Anomalia",
]

COLUMNAS_ENTIDAD = [
    "RUC_Entidad", "Entidad", "Tipo_Entidad", "Region", "Provincia_Entidad", "Distrito_Entidad",
    "Ambito", "Macrorregion",
]

COLUMNAS_PROVEEDOR = [
    "Proveedor_ID", "Proveedor_Rotulo", "Tipo_Persona", "Estado_RUC", "Condicion_RUC", "Alerta_Proveedor",
    "Tipo_Contribuyente_Proveedor", "Actividad_Economica_Proveedor", "Rango_Trabajadores", "Region_Proveedor",
]


def acortar_catalogo(catalogo: str, nombre: str) -> str:
    """
    Devuelve el nombre corto de un catálogo para los ejes de los gráficos.

    Args:
        catalogo: Catálogo normalizado (sin tildes, en mayúsculas).
        nombre: Nombre del catálogo con tildes.

    Returns:
        El nombre corto de CATALOGOS_CORTOS o, para un catálogo nuevo, su
        nombre hasta la primera coma con mayúscula inicial.
    """
    if catalogo in CATALOGOS_CORTOS:
        return CATALOGOS_CORTOS[catalogo]
    return nombre.split(",")[0].strip().capitalize()


def extraer_id_orden(url: pd.Series) -> pd.Series:
    """
    Extrae el número interno de cada orden de su enlace público.

    Args:
        url: Enlaces de las órdenes.

    Returns:
        El número de cada orden (Int64).

    Raises:
        ErrorValidacionDatos: Si algún enlace no sigue la plantilla esperada,
            porque Power BI armaría un enlace roto.
    """
    identificador = url.astype(str).str.extract(PATRON_ID_ORDEN, expand=False)
    sin_patron = int(identificador.isna().sum())
    if sin_patron:
        raise ErrorValidacionDatos(
            f"[Power BI] {sin_patron:,} enlaces de órdenes no siguen la plantilla PLANTILLA_URL_ORDEN. "
            "Revisar src/configuracion.py."
        )
    return identificador.astype("int64").astype("Int64")


def construir_hechos(df: pd.DataFrame) -> pd.DataFrame:
    """
    Arma la tabla de hechos de órdenes.

    Args:
        df: Dataset con todas las fases.

    Returns:
        Una fila por orden con llaves, montos y resultados.
    """
    hechos = df.assign(
        ID_Orden_Compra=extraer_id_orden(df["URL_Orden"]),
        Fecha=df["Fecha_Formalizacion"].dt.normalize(),
    )[COLUMNAS_HECHOS]

    # Power BI lee mejor texto que el tipo categórico de Arrow; Parquet
    # igual guarda cada columna de texto con su diccionario de valores
    categoricas = hechos.select_dtypes("category").columns
    return hechos.astype({col: object for col in categoricas})


def construir_dim_entidad(df: pd.DataFrame) -> pd.DataFrame:
    """
    Construye la dimensión de entidades compradoras.

    Args:
        df: Dataset con los datos de la entidad.

    Returns:
        Una fila por entidad, con sus órdenes y su monto en todo el periodo.
    """
    dim = df[COLUMNAS_ENTIDAD].drop_duplicates("RUC_Entidad").astype(object).set_index("RUC_Entidad")
    dim["Ordenes"] = df.groupby("RUC_Entidad")["Orden"].size()
    dim["Monto"] = df.groupby("RUC_Entidad")["Total"].sum().round(2)
    return dim.reset_index().sort_values("Monto", ascending=False).reset_index(drop=True)


def construir_dim_proveedor(df: pd.DataFrame) -> pd.DataFrame:
    """
    Construye la dimensión de proveedores con su situación en el padrón.

    Args:
        df: Dataset con los datos del proveedor.

    Returns:
        Una fila por proveedor, con sus órdenes, su monto y sus fechas de
        primera y última orden.
    """
    dim = df[COLUMNAS_PROVEEDOR].drop_duplicates("Proveedor_ID").astype(object).set_index("Proveedor_ID")
    por_proveedor = df.groupby("Proveedor_ID", observed=True)
    dim["Ordenes"] = por_proveedor["Orden"].size()
    dim["Monto"] = por_proveedor["Total"].sum().round(2)
    dim["Entidades"] = por_proveedor["RUC_Entidad"].nunique()
    dim["Primera_Orden"] = por_proveedor["Fecha_Formalizacion"].min().dt.strftime("%Y-%m-%d")
    dim["Ultima_Orden"] = por_proveedor["Fecha_Formalizacion"].max().dt.strftime("%Y-%m-%d")
    return dim.reset_index().sort_values("Monto", ascending=False).reset_index(drop=True)


def construir_dim_catalogo(resumen_catalogos: pd.DataFrame, series_pronostico: set[str]) -> pd.DataFrame:
    """
    Construye la dimensión de catálogos con su resumen y su serie de
    pronóstico.

    Args:
        resumen_catalogos: Resumen por catálogo de las métricas.
        series_pronostico: Catálogos con serie propia en la Fase 4.

    Returns:
        Una fila por catálogo, más la fila del grupo de otros catálogos que
        usa el pronóstico.
    """
    categoricas = resumen_catalogos.select_dtypes("category").columns
    dim = resumen_catalogos.astype({col: object for col in categoricas})
    dim.insert(1, "Catalogo_Corto", [
        acortar_catalogo(catalogo, nombre) for catalogo, nombre in zip(dim["Catalogo"], dim["Catalogo_Nombre"])
    ])
    dim["Serie_Pronostico"] = dim["Catalogo"].where(dim["Catalogo"].isin(series_pronostico), CATALOGO_OTROS)
    dim["Orden_Monto"] = range(1, len(dim) + 1)

    otros = pd.DataFrame([{
        "Catalogo": CATALOGO_OTROS,
        "Catalogo_Corto": acortar_catalogo(CATALOGO_OTROS, CATALOGO_OTROS),
        "Catalogo_Nombre": "OTROS CATÁLOGOS",
        "Serie_Pronostico": CATALOGO_OTROS,
        "Orden_Monto": len(dim) + 1,
    }])
    dim = pd.concat([dim, otros], ignore_index=True)

    # Nombre corto de la serie, para el segmentador de la página de
    # pronóstico: elegir un catálogo sin serie propia muestra el grupo de
    # otros catálogos, que es donde se pronostica
    cortos = dim.set_index("Catalogo")["Catalogo_Corto"]
    dim["Serie_Pronostico_Corto"] = dim["Serie_Pronostico"].map(cortos)

    # La fila agregada deja vacíos los conteos; Int64 los mantiene enteros
    conteos = ["Ordenes", "Entidades", "Meses_Con_Compras", "Proveedores"]
    return dim.astype({col: "Int64" for col in conteos})


def construir_dim_region() -> pd.DataFrame:
    """
    Construye la dimensión de departamentos con su macrorregión, sus
    coordenadas y su celda en el mapa de cuadrícula.

    Returns:
        Una fila por departamento más la de región no determinada.
    """
    filas = [
        {
            "Region": region,
            "Codigo": CODIGOS_DEPARTAMENTOS[region],
            "Macrorregion": macrorregion,
            "Latitud": COORDENADAS_DEPARTAMENTOS[region][0],
            "Longitud": COORDENADAS_DEPARTAMENTOS[region][1],
            "Fila_Mapa": CELDAS_MAPA[region][0],
            "Columna_Mapa": CELDAS_MAPA[region][1],
        }
        for macrorregion, regiones in MACRORREGIONES.items()
        for region in regiones
    ]

    # Sin coordenadas ni celda para que ningún mapa la ubique en el país
    filas.append({"Region": REGION_NO_DETERMINADA, "Codigo": "ND", "Macrorregion": REGION_NO_DETERMINADA})
    dim = pd.DataFrame(filas).sort_values("Region").reset_index(drop=True)
    return dim.astype({"Fila_Mapa": "Int64", "Columna_Mapa": "Int64"})


# Rangos de la participación del proveedor principal en cada par
# entidad-catálogo, para el histograma del dashboard
RANGOS_PARTICIPACION = [0, 0.2, 0.4, 0.6, 0.8, 1.0001]
ETIQUETAS_PARTICIPACION = ["0-20%", "20-40%", "40-60%", "60-80%", "80-100%"]


def preparar_dependencia(dependencia: pd.DataFrame) -> pd.DataFrame:
    """
    Agrega a cada par entidad-catálogo el rango de participación de su
    proveedor principal.

    Args:
        dependencia: Resumen por par de la Fase 2.

    Returns:
        El resumen con Rango_Participacion y su número de orden.
    """
    rango = pd.cut(
        dependencia["Participacion_Principal"], bins=RANGOS_PARTICIPACION,
        labels=ETIQUETAS_PARTICIPACION, right=False,
    )
    return dependencia.assign(
        Rango_Participacion=rango.astype(object),
        Orden_Rango=rango.cat.codes + 1,
    )


def construir_modelo_estrella(
    df: pd.DataFrame,
    resumen_catalogos: pd.DataFrame,
    dependencia: pd.DataFrame,
    pronostico: pd.DataFrame,
    pronostico_total: pd.DataFrame,
    metricas_pronostico: pd.DataFrame,
    calidad: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """
    Ejecuta la Fase 5 y arma las tablas del modelo estrella.

    Args:
        df: Dataset con todas las fases.
        resumen_catalogos: Resumen por catálogo.
        dependencia: Resumen por par entidad-catálogo de la Fase 2.
        pronostico: Pronóstico por catálogo de la Fase 4.
        pronostico_total: Pronóstico del total mensual.
        metricas_pronostico: Error de cada modelo en la evaluación.
        calidad: Reporte de calidad de datos del ETL.

    Returns:
        Las tablas del modelo, con el nombre de archivo como llave. La tabla
        de hechos usa extensión .parquet y las demás .csv.

    Raises:
        ErrorValidacionDatos: Si faltan columnas o hay llaves de la tabla de
            hechos sin fila en su dimensión.
    """
    print("\nFASE 5: modelo estrella para Power BI")
    # ID_Orden_Compra y Fecha se derivan aquí; el resto debe venir de las fases
    requeridas = [col for col in COLUMNAS_HECHOS if col not in ("ID_Orden_Compra", "Fecha")]
    validar_columnas(df, requeridas + COLUMNAS_ENTIDAD + COLUMNAS_PROVEEDOR + ["URL_Orden", "Fecha_Formalizacion"], "Power BI")

    hechos = construir_hechos(df)
    dim_entidad = construir_dim_entidad(df)
    dim_proveedor = construir_dim_proveedor(df)
    dim_catalogo = construir_dim_catalogo(resumen_catalogos, set(pronostico["Catalogo"]))
    dim_region = construir_dim_region()

    validar_llaves(hechos, dim_entidad, "RUC_Entidad")
    validar_llaves(hechos, dim_proveedor, "Proveedor_ID")
    validar_llaves(hechos, dim_catalogo, "Catalogo")
    validar_llaves(dim_entidad, dim_region, "Region")
    validar_llaves(dependencia, dim_entidad, "RUC_Entidad")
    validar_llaves(dependencia, dim_catalogo, "Catalogo")
    validar_llaves(pronostico, dim_catalogo, "Catalogo")

    print(
        f"   Hechos: {len(hechos):,} órdenes | Entidades: {len(dim_entidad):,} | Proveedores: {len(dim_proveedor):,} | "
        f"Catálogos: {len(dim_catalogo) - 1} | Departamentos: {len(dim_region) - 1}"
    )
    return {
        "Ordenes.parquet": hechos,
        "Dim_Entidad.csv": dim_entidad,
        "Dim_Proveedor.csv": dim_proveedor,
        "Dim_Catalogo.csv": dim_catalogo,
        "Dim_Region.csv": dim_region,
        "Dependencia.csv": preparar_dependencia(dependencia),
        "Pronostico.csv": pronostico.assign(
            Fecha=pronostico["Fecha"].dt.strftime("%Y-%m-%d"), Horizonte=pronostico["Horizonte"].astype("Int64"),
        ),
        "Pronostico_Total.csv": pronostico_total.assign(Fecha=pronostico_total["Fecha"].dt.strftime("%Y-%m-%d")),
        "Metricas_Pronostico.csv": metricas_pronostico,
        # Paso conserva el orden en que el ETL hizo cada chequeo
        "Calidad_Datos.csv": calidad.assign(Paso=range(1, len(calidad) + 1)),
    }
