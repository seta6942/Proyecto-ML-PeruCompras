"""
Fase 1a: extracción de los archivos mensuales de órdenes de compra.

Lee cada archivo, detecta su codificación y separador, homologa sus columnas
con MAPEO_COLUMNAS y concatena los meses. Un archivo que no se puede leer
queda en el registro de lectura y no detiene la lectura de los demás.
"""

import csv
from pathlib import Path

import pandas as pd

from src.configuracion import ENCODINGS, MAPEO_COLUMNAS, SEPARADORES_POSIBLES
from src.limpieza import extraer_periodo_archivo, normalizar_cabecera
from src.validacion import ErrorValidacionDatos, detectar_columnas_sin_mapeo

# Errores esperables al leer un archivo dañado o con un formato inesperado.
# UnicodeDecodeError y ParserError heredan de ValueError.
ERRORES_LECTURA = (ValueError, OSError)


def listar_archivos(dir_datos: Path) -> list[Path]:
    """
    Lista los archivos CSV mensuales de la carpeta indicada.

    Args:
        dir_datos: Carpeta con los archivos de órdenes de compra.

    Returns:
        Rutas de los archivos ordenadas por nombre (y por tanto por periodo).

    Raises:
        FileNotFoundError: Si la carpeta no existe o no contiene archivos CSV.
    """
    if not dir_datos.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de datos {dir_datos}. Ejecutar antes la Fase 0 (descarga).")

    archivos = sorted(dir_datos.glob("*.csv"))
    if not archivos:
        raise FileNotFoundError(f"La carpeta {dir_datos} no contiene archivos CSV.")
    return archivos


def detectar_formato(ruta: Path) -> tuple[str, str]:
    """
    Detecta la codificación y el separador de un archivo CSV.

    La codificación se prueba decodificando el archivo completo en el orden de
    ENCODINGS: un archivo Latin-1 con tildes falla como UTF-8 y pasa a la
    siguiente. Leer todo el archivo es más lento, pero evita el falso positivo
    de revisar solo el inicio, que puede no tener ninguna tilde. El separador
    es el carácter de SEPARADORES_POSIBLES que más se repite en la cabecera.

    Args:
        ruta: Ruta del archivo CSV.

    Returns:
        La codificación y el separador.

    Raises:
        ValueError: Si ninguna codificación puede leer el archivo.
    """
    contenido = ruta.read_bytes()
    for encoding in ENCODINGS:
        try:
            texto = contenido.decode(encoding)
        except UnicodeDecodeError:
            continue
        cabecera = texto.split("\n", 1)[0]
        separador = max(SEPARADORES_POSIBLES, key=cabecera.count)
        return encoding, separador

    raise ValueError(f"Ninguna codificación de {ENCODINGS} pudo leer {ruta.name}.")


def contar_registros_csv(ruta: Path, encoding: str, separador: str) -> int:
    """
    Cuenta los registros de un CSV con el lector de la librería estándar, de
    forma independiente a pandas.

    Sirve para comprobar que la lectura no descartó filas en silencio. Recorre
    el archivo una vez más, pero línea por línea, así que no lo carga entero
    en memoria.

    Args:
        ruta: Ruta del archivo CSV.
        encoding: Codificación del archivo.
        separador: Separador de columnas.

    Returns:
        Número de registros sin contar la cabecera.
    """
    with open(ruta, encoding=encoding, newline="") as archivo:
        return sum(1 for fila in csv.reader(archivo, delimiter=separador) if fila) - 1


def leer_archivo(ruta: Path) -> tuple[pd.DataFrame, int, str]:
    """
    Lee un archivo mensual de órdenes de compra.

    Todas las columnas se leen como texto: así pandas no infiere tipos
    distintos en cada mes y los RUC no pierden dígitos al pasar por float.
    La conversión a números y fechas se hace después, de forma explícita.

    Args:
        ruta: Ruta del archivo CSV.

    Returns:
        El DataFrame leído, el número de registros según el conteo
        independiente y la codificación detectada.

    Raises:
        ValueError, OSError: Si el archivo no se puede leer.
    """
    encoding, separador = detectar_formato(ruta)
    df = pd.read_csv(ruta, sep=separador, encoding=encoding, dtype=str, keep_default_na=False, na_values=[""])
    return df, contar_registros_csv(ruta, encoding, separador), encoding


def homologar_columnas(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """
    Lleva los nombres de columna de un archivo al esquema canónico.

    Args:
        df: Archivo recién leído.

    Returns:
        El archivo con las columnas renombradas según MAPEO_COLUMNAS y la
        lista de columnas que el mapeo no reconoce.
    """
    df.columns = [normalizar_cabecera(col) for col in df.columns]
    columnas_sin_mapeo = detectar_columnas_sin_mapeo(df.columns, MAPEO_COLUMNAS)
    return df.rename(columns=MAPEO_COLUMNAS), columnas_sin_mapeo


def extraer_ordenes(dir_datos: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Lee todos los archivos mensuales y los concatena en un único DataFrame.

    Cada archivo se procesa por separado: si uno falla, el error queda en el
    registro de lectura y se continúa con los demás. Cada fila conserva el
    periodo y el nombre de su archivo para rastrear su origen.

    Args:
        dir_datos: Carpeta con los archivos de órdenes de compra.

    Returns:
        Los meses concatenados y el registro de lectura, con una fila por
        archivo (estado, codificación, filas leídas y esperadas, columnas sin
        mapeo y detalle del error).

    Raises:
        FileNotFoundError: Si la carpeta no existe o no tiene archivos.
        ErrorValidacionDatos: Si no se pudo leer ningún archivo.
    """
    print("\nFASE 1: ETL multi-archivo")

    dataframes = []
    registro = []

    for ruta in listar_archivos(dir_datos):
        periodo = extraer_periodo_archivo(ruta)
        try:
            df, filas_esperadas, encoding = leer_archivo(ruta)
        except ERRORES_LECTURA as error:
            print(f"   {ruta.name}: no se pudo leer ({error})")
            registro.append({
                "Archivo": ruta.name, "Periodo": periodo, "Estado": "ERROR", "Codificacion": "",
                "Filas_Leidas": 0, "Filas_Esperadas": None, "Columnas_Sin_Mapeo": "", "Detalle": str(error),
            })
            continue

        df, columnas_sin_mapeo = homologar_columnas(df)
        df["Periodo_Archivo"] = periodo
        df["Archivo"] = ruta.name
        dataframes.append(df)

        avisos = []
        if len(df) != filas_esperadas:
            avisos.append(f"{filas_esperadas - len(df):,} filas no leídas")
        if columnas_sin_mapeo:
            avisos.append(f"columnas sin mapeo: {columnas_sin_mapeo}")
        if avisos:
            print(f"   {ruta.name}: {len(df):,} filas | Aviso: {'; '.join(avisos)}")

        registro.append({
            "Archivo": ruta.name, "Periodo": periodo, "Estado": "CON AVISOS" if avisos else "OK",
            "Codificacion": encoding, "Filas_Leidas": len(df), "Filas_Esperadas": filas_esperadas,
            "Columnas_Sin_Mapeo": ", ".join(columnas_sin_mapeo), "Detalle": "; ".join(avisos),
        })

    if not dataframes:
        raise ErrorValidacionDatos("No se pudo leer ninguno de los archivos de órdenes de compra.")

    registro = pd.DataFrame(registro)
    df_ordenes = pd.concat(dataframes, ignore_index=True, sort=False)
    print(
        f"   Archivos leídos: {len(dataframes)} de {len(registro)} "
        f"({registro['Periodo'].min()} a {registro['Periodo'].max()}), "
        f"codificaciones: {registro['Codificacion'].value_counts().to_dict()}"
    )
    print(f"   Filas concatenadas: {len(df_ordenes):,}")
    return df_ordenes, registro
