"""
Funciones de limpieza de texto, montos, fechas y RUC usadas por el ETL.

Con más de 500 mil órdenes, aplicar una función de Python fila por fila con
.apply() cuesta segundos por columna. Por eso cada función recibe una columna
completa y usa los métodos vectorizados de pandas (.str, to_datetime,
to_numeric), que recorren los datos en código compilado. Solo los valores que
el camino rápido no reconoce pasan por una conversión fila por fila.
"""

import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

from src.configuracion import PATRON_ACUERDO_MARCO, PESOS_DIGITO_RUC, SIN_CODIGO

# Formatos de fecha en el orden en que se prueban. Casi todos los archivos usan
# ISO con segundos; el de junio de 2024 se publicó como "30/06/2024 23:05"
# (día/mes/año sin segundos), y el diccionario oficial declara día/mes/año
# con segundos. %d y %m aceptan también un solo dígito ("1/07/2024").
FORMATO_FECHA_ISO = "%Y-%m-%d %H:%M:%S"
FORMATOS_FECHA = [FORMATO_FECHA_ISO, "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d", "%d/%m/%Y"]


def normalizar_cabecera(nombre: str) -> str:
    """
    Lleva un nombre de columna a mayúsculas, sin tildes ni caracteres extraños.

    Según la codificación del archivo, "ORDEN_ELECTRÓNICA" puede llegar con la
    tilde o con un carácter de reemplazo. Al quitar tildes y dejar solo letras,
    dígitos y guiones bajos, todas las variantes coinciden con MAPEO_COLUMNAS.

    Args:
        nombre: Nombre de columna tal como viene en el archivo.

    Returns:
        El nombre normalizado, por ejemplo "ORDEN_ELECTRONICA".
    """
    nfkd = unicodedata.normalize("NFKD", nombre.strip().strip("\ufeff"))
    sin_tilde = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9_]", "", sin_tilde.upper())


def limpiar_espacios(serie: pd.Series) -> pd.Series:
    """
    Quita tabulaciones y espacios sobrantes de una columna de texto.

    Cerca del 2% de las celdas de los archivos empieza con una tabulación
    ("\\tACEPTADA"). Sin limpiarla, el mismo estado, RUC o acuerdo marco
    aparecería como dos valores distintos.

    Args:
        serie: Columna de texto.

    Returns:
        La columna sin espacios al inicio ni al final, con los espacios
        internos repetidos reducidos a uno y las celdas vacías como NaN.
    """
    limpia = serie.str.replace(r"\s+", " ", regex=True).str.strip()
    return limpia.replace("", np.nan)


def normalizar_texto(serie: pd.Series) -> pd.Series:
    """
    Deja una columna de texto en mayúsculas y sin tildes.

    Sirve para comparar y agrupar: "Útiles" y "UTILES" quedan iguales. La
    descomposición NFKD separa cada letra de su tilde y la codificación ASCII
    con errors="ignore" descarta las tildes sueltas.

    Args:
        serie: Columna de texto ya sin espacios sobrantes.

    Returns:
        La columna normalizada.
    """
    return (
        serie.str.normalize("NFKD")
        .str.encode("ascii", errors="ignore")
        .str.decode("ascii")
        .str.upper()
        .pipe(limpiar_espacios)
    )


def convertir_fechas(serie: pd.Series) -> tuple[pd.Series, dict[str, int]]:
    """
    Convierte una columna de fechas en texto a datetime.

    Cada formato de FORMATOS_FECHA se prueba de forma vectorizada solo sobre
    los valores que el anterior no reconoció. Con un formato fijo, pandas no
    tiene que inferirlo valor por valor, lo que en 500 mil filas es varias
    veces más rápido que dejar que lo adivine, y no confunde día y mes en
    fechas como 05/06/2024.

    Args:
        serie: Columna de fechas como texto.

    Returns:
        La columna como datetime (los valores vacíos o no reconocidos quedan
        como NaT) y el número de valores convertidos con cada formato.
    """
    resultado = pd.Series(pd.NaT, index=serie.index, dtype="datetime64[ns]")
    pendientes = serie.notna()
    conteo_formatos = {}

    for formato in FORMATOS_FECHA:
        if not pendientes.any():
            break
        convertidas = pd.to_datetime(serie[pendientes], format=formato, errors="coerce").dropna()
        resultado.loc[convertidas.index] = convertidas
        conteo_formatos[formato] = len(convertidas)
        pendientes &= resultado.isna()

    return resultado, conteo_formatos


def convertir_monto_texto(valor: str) -> float:
    """
    Convierte a float un monto con separadores de miles o coma decimal.

    Es el camino lento de convertir_montos: solo se usa con los valores que
    pd.to_numeric no reconoce, como '1,234.56', '1.234,56' o 'S/ 1234'.

    Args:
        valor: Monto como texto.

    Returns:
        El monto, o NaN si no contiene un número reconocible.
    """
    texto = re.sub(r"[^\d.,-]", "", str(valor))
    if not re.search(r"\d", texto):
        return np.nan

    if "," in texto and "." in texto:
        # El separador que aparece al final es el decimal
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", "") if texto.count(",") > 1 else texto.replace(",", ".")
    elif texto.count(".") > 1:
        texto = texto.replace(".", "")

    try:
        return float(texto)
    except ValueError:
        return np.nan


def convertir_montos(serie: pd.Series) -> tuple[pd.Series, int]:
    """
    Convierte una columna de montos en texto a float.

    Los archivos usan punto decimal sin separador de miles, así que casi todos
    los valores pasan por pd.to_numeric de una sola vez. Solo los que fallan
    se convierten uno a uno con convertir_monto_texto.

    Args:
        serie: Columna de montos como texto.

    Returns:
        La columna como float y el número de valores que necesitaron el
        camino lento.
    """
    montos = pd.to_numeric(serie, errors="coerce")
    no_reconocidos = montos.isna() & serie.notna()

    if no_reconocidos.any():
        montos.loc[no_reconocidos] = serie[no_reconocidos].map(convertir_monto_texto)

    return montos, int(no_reconocidos.sum())


def separar_acuerdo_marco(serie: pd.Series) -> pd.DataFrame:
    """
    Separa el código de la edición del acuerdo marco y el nombre del catálogo.

    Ejemplo: "EXT-CE-2021-7 UTILES DE ESCRITORIO, PAPELES Y CARTONES" da el
    código "EXT-CE-2021-7" y el catálogo "UTILES DE ESCRITORIO, PAPELES Y
    CARTONES". Si el valor no trae código, todo el texto es el catálogo.

    Args:
        serie: Columna Acuerdo_Marco ya normalizada.

    Returns:
        Un DataFrame con las columnas Codigo_Acuerdo y Catalogo.
    """
    partes = serie.str.extract(PATRON_ACUERDO_MARCO)
    return pd.DataFrame({
        "Codigo_Acuerdo": partes["codigo"].fillna(SIN_CODIGO),
        "Catalogo": partes["catalogo"].fillna(serie),
    })


def validar_digito_ruc(serie: pd.Series) -> pd.Series:
    """
    Comprueba el dígito verificador de cada RUC con el algoritmo módulo 11.

    El cálculo se hace sobre los RUC únicos (unos pocos miles, muchos menos
    que las filas) con una matriz de dígitos de NumPy y luego se mapea a la
    columna completa.

    Args:
        serie: Columna de RUC como texto.

    Returns:
        Una columna booleana: True si el RUC tiene 11 dígitos y su dígito
        verificador es correcto.
    """
    unicos = pd.Series(serie.dropna().unique())
    formato_ok = unicos.str.fullmatch(r"\d{11}")
    validos = pd.Series(False, index=unicos.index)

    if formato_ok.any():
        digitos = np.array([list(ruc) for ruc in unicos[formato_ok]], dtype=int)
        suma = digitos[:, :10] @ np.array(PESOS_DIGITO_RUC)
        verificador = 11 - suma % 11
        # Los restos 10 y 11 se escriben como 0 y 1
        verificador = np.where(verificador == 10, 0, np.where(verificador == 11, 1, verificador))
        validos.loc[formato_ok] = verificador == digitos[:, 10]

    return serie.map(dict(zip(unicos, validos))).fillna(False).astype(bool)


def extraer_periodo_archivo(ruta: Path) -> str:
    """
    Extrae el periodo AAAAMM del nombre de un archivo mensual.

    Ejemplos:
        'ReportePCBienes202611.csv'   -> '202611'
        'ReportePCBienes202302_0.csv' -> '202302'

    Args:
        ruta: Ruta del archivo.

    Returns:
        El periodo, o una cadena vacía si el nombre no lo contiene.
    """
    coincidencia = re.search(r"(20\d{2}(?:0[1-9]|1[0-2]))", ruta.stem)
    return coincidencia.group(1) if coincidencia else ""


def convertir_a_categoria(df: pd.DataFrame, columnas: list[str]) -> pd.DataFrame:
    """
    Convierte columnas de texto repetitivo al tipo category de pandas.

    Las agrupaciones sobre columnas categóricas deben usar observed=True: con
    el valor por defecto de pandas 1.x, groupby crea una fila por cada
    combinación posible de categorías, aunque no exista en los datos.

    Args:
        df: Dataset a optimizar.
        columnas: Columnas a convertir; las que no existen se ignoran.

    Returns:
        El dataset con esas columnas como category.
    """
    for col in columnas:
        if col in df.columns:
            df[col] = df[col].astype("category")
    return df
