"""
Enriquecimiento de proveedores y entidades con el padrón RUC de SUNAT.

El padrón tiene más de 20 millones de contribuyentes y ocupa 3.5 GB sin
comprimir. Se lee directamente desde el ZIP, por trozos y solo con las
columnas necesarias, y se conservan únicamente los RUC que aparecen en las
órdenes (unos 6 000). El resultado se guarda en Parquet: las ejecuciones
siguientes lo leen en milisegundos mientras no cambie el corte del padrón ni
aparezcan RUC nuevos.
"""

import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from src.configuracion import (
    COLS_CATEGORICAS_PADRON,
    COLUMNAS_PADRON,
    CONDICION_HABIDO,
    ESTADO_ACTIVO,
    PARQUET_PADRON,
    RANGOS_TRABAJADORES,
    SIN_PADRON,
    TAMANIO_TROZO_PADRON,
    TRABAJADORES_SIN_DATO,
    VALOR_NO_DISPONIBLE,
)
from src.limpieza import convertir_a_categoria, extraer_periodo_archivo
from src.validacion import validar_columnas


def ubicar_padron(dir_padron: Path) -> Path:
    """
    Devuelve el ZIP del padrón más reciente de la carpeta.

    Args:
        dir_padron: Carpeta con los cortes del padrón RUC.

    Returns:
        Ruta del ZIP con el periodo más reciente.

    Raises:
        FileNotFoundError: Si no hay ningún corte descargado.
    """
    cortes = sorted(dir_padron.glob("PadronRUC_*.zip"), key=extraer_periodo_archivo)
    if not cortes:
        raise FileNotFoundError(f"No hay cortes del padrón RUC en {dir_padron}. Ejecutar antes la Fase 0 (descarga).")
    return cortes[-1]


def filtrar_padron(ruta_zip: Path, rucs: set[str]) -> pd.DataFrame:
    """
    Lee el padrón por trozos y conserva solo los RUC indicados.

    Cada RUC del padrón se busca en un conjunto, así que el filtro recorre el
    padrón una sola vez. En memoria solo quedan el trozo actual y las
    coincidencias, porque el padrón nunca se carga completo.

    Args:
        ruta_zip: ZIP del padrón RUC.
        rucs: RUC de proveedores y entidades presentes en las órdenes.

    Returns:
        Las filas del padrón de esos RUC, con los nombres de COLUMNAS_PADRON.
    """
    with zipfile.ZipFile(ruta_zip) as archivo_zip:
        nombre_csv = next(nombre for nombre in archivo_zip.namelist() if nombre.lower().endswith(".csv"))
        with archivo_zip.open(nombre_csv) as csv_padron:
            lector = pd.read_csv(
                csv_padron,
                dtype=str,
                usecols=list(COLUMNAS_PADRON),
                chunksize=TAMANIO_TROZO_PADRON,
                encoding="utf-8",
                encoding_errors="replace",
            )
            coincidencias = [trozo[trozo["RUC"].isin(rucs)] for trozo in lector]

    return pd.concat(coincidencias, ignore_index=True).rename(columns=COLUMNAS_PADRON)


def cargar_padron(dir_padron: Path, rucs: set[str]) -> tuple[pd.DataFrame, str]:
    """
    Obtiene las filas del padrón para los RUC indicados, con caché en Parquet.

    La caché guarda el periodo del padrón y los RUC buscados (encontrados o
    no). Se reutiliza si el periodo coincide y ya contiene todos los RUC
    pedidos; si aparece un RUC nuevo, se vuelve a recorrer el padrón.

    Args:
        dir_padron: Carpeta con los cortes del padrón.
        rucs: RUC de proveedores y entidades.

    Returns:
        Las filas del padrón y el periodo del corte usado.
    """
    ruta_zip = ubicar_padron(dir_padron)
    periodo = extraer_periodo_archivo(ruta_zip)

    if PARQUET_PADRON.exists():
        cache = pd.read_parquet(PARQUET_PADRON)
        if (cache["Periodo_Padron"] == periodo).all() and rucs <= set(cache["RUC_Buscado"]):
            print(f"   Padrón {periodo}: se usa la caché ({PARQUET_PADRON.name})")
            return cache[cache["RUC"].notna()].drop(columns=["RUC_Buscado", "Periodo_Padron"]), periodo

    print(f"   Padrón {periodo}: recorriendo {ruta_zip.name} por trozos de {TAMANIO_TROZO_PADRON:,} filas...")
    padron = filtrar_padron(ruta_zip, rucs)

    # Se guardan también los RUC no encontrados (con el resto de columnas
    # vacías) para saber que ya se buscaron y no repetir la lectura
    cache = (
        pd.DataFrame({"RUC_Buscado": sorted(rucs)})
        .merge(padron, left_on="RUC_Buscado", right_on="RUC", how="left")
        .assign(Periodo_Padron=periodo)
    )
    PARQUET_PADRON.parent.mkdir(parents=True, exist_ok=True)
    cache.to_parquet(PARQUET_PADRON, index=False)
    return padron, periodo


def clasificar_trabajadores(trabajadores: pd.Series) -> pd.Series:
    """
    Agrupa el número de trabajadores declarados en los rangos configurados.

    Args:
        trabajadores: Número de trabajadores (float, NaN si no hay dato).

    Returns:
        El rango de cada valor, o TRABAJADORES_SIN_DATO.
    """
    limites = [-0.5] + [maximo + 0.5 for _, maximo in RANGOS_TRABAJADORES.values()]
    rangos = pd.cut(trabajadores, bins=limites, labels=list(RANGOS_TRABAJADORES))
    return rangos.astype(object).fillna(TRABAJADORES_SIN_DATO)


def construir_alerta_proveedor(estado: pd.Series, condicion: pd.Series) -> pd.Series:
    """
    Resume en una etiqueta la situación tributaria de cada proveedor.

    Args:
        estado: Estado del RUC en el padrón (ACTIVO, BAJA...).
        condicion: Condición del domicilio fiscal (HABIDO, NO HABIDO...).

    Returns:
        "SIN ALERTA", "NO FIGURA EN EL PADRON", el estado distinto de activo o
        la condición distinta de habido, en ese orden de prioridad.
    """
    return pd.Series(
        np.select(
            [estado == SIN_PADRON, estado != ESTADO_ACTIVO, condicion != CONDICION_HABIDO],
            [SIN_PADRON, estado, condicion],
            default="SIN ALERTA",
        ),
        index=estado.index,
    )


def enriquecer_con_padron(df: pd.DataFrame, dir_padron: Path) -> tuple[pd.DataFrame, str]:
    """
    Agrega a cada orden los datos del padrón de su proveedor y de su entidad.

    Del proveedor se toman estado, condición, tipo de contribuyente,
    actividad, trabajadores y ubicación; de la entidad, su tipo y su
    ubicación. El departamento de la entidad es el que ubica geográficamente
    la compra.

    Args:
        df: Órdenes consolidadas.
        dir_padron: Carpeta con los cortes del padrón.

    Returns:
        Las órdenes enriquecidas y el periodo del padrón usado.
    """
    validar_columnas(df, ["RUC_Proveedor", "RUC_Entidad", "RUC_Proveedor_Valido", "RUC_Entidad_Valido"], "Padrón")

    rucs = set(df.loc[df["RUC_Proveedor_Valido"] == 1, "RUC_Proveedor"]) | set(df.loc[df["RUC_Entidad_Valido"] == 1, "RUC_Entidad"])
    padron, periodo = cargar_padron(dir_padron, rucs)
    padron = padron.drop_duplicates("RUC").set_index("RUC")

    # El padrón marca la falta de dato como "NO DISPONIBLE"; se lleva a NaN
    # para que no cuente como un valor más
    padron = padron.replace(VALOR_NO_DISPONIBLE, np.nan)
    padron["Trabajadores"] = pd.to_numeric(padron["Trabajadores"], errors="coerce")

    proveedores = padron.add_suffix("_Proveedor")
    entidades = padron[["Tipo_Contribuyente", "Departamento", "Provincia", "Distrito"]].add_suffix("_Entidad")
    df = df.join(proveedores, on="RUC_Proveedor").join(entidades, on="RUC_Entidad")

    df = df.rename(columns={
        "Estado_RUC_Proveedor": "Estado_RUC", "Condicion_RUC_Proveedor": "Condicion_RUC",
        "Tipo_Contribuyente_Entidad": "Tipo_Entidad",
    })
    sin_padron = df["Estado_RUC"].isna()
    df["Estado_RUC"] = df["Estado_RUC"].fillna(SIN_PADRON)
    df["Condicion_RUC"] = df["Condicion_RUC"].fillna(SIN_PADRON)
    df["Rango_Trabajadores"] = clasificar_trabajadores(df["Trabajadores_Proveedor"])
    df["Alerta_Proveedor"] = construir_alerta_proveedor(df["Estado_RUC"], df["Condicion_RUC"])

    df = convertir_a_categoria(df, COLS_CATEGORICAS_PADRON)

    proveedores_sin_padron = df.loc[sin_padron, "RUC_Proveedor"].nunique()
    entidades_sin_padron = df.loc[df["Departamento_Entidad"].isna(), "RUC_Entidad"].nunique()
    print(
        f"   Proveedores sin registro en el padrón {periodo}: {proveedores_sin_padron:,} de "
        f"{df['RUC_Proveedor'].nunique():,} | Entidades sin departamento: {entidades_sin_padron:,}"
    )
    return df, periodo
