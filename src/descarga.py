"""
Fase 0: descarga incremental desde la Plataforma Nacional de Datos Abiertos.

Consulta la API del portal (DKAN, compatible con la API de acción de CKAN),
identifica los archivos mensuales de cada dataset y descarga solo los que
faltan o cambiaron de tamaño. Una descarga que falla queda en el registro y no
detiene las demás: el pipeline continúa con los archivos que ya están en disco.
"""

import re
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

from src.configuracion import (
    API_PORTAL,
    DATASETS_PORTAL,
    INTENTOS_DESCARGA,
    PAUSA_ENTRE_DESCARGAS,
    TAMANIO_BLOQUE_DESCARGA,
    TIEMPO_ESPERA_API,
    USER_AGENT,
)

# Errores de red esperables: caída del portal, tiempo de espera agotado o una
# respuesta HTTP de error. Cualquier otra excepción indica un error de código.
ERRORES_RED = (requests.ConnectionError, requests.Timeout, requests.HTTPError)


def crear_sesion() -> requests.Session:
    """
    Crea una sesión HTTP con el User-Agent del pipeline.

    Una sesión reutiliza la conexión TCP entre peticiones al mismo servidor,
    lo que ahorra el saludo TLS en cada uno de los ~60 archivos mensuales.

    Returns:
        Sesión configurada.
    """
    sesion = requests.Session()
    sesion.headers["User-Agent"] = USER_AGENT
    return sesion


def consultar_recursos(sesion: requests.Session, id_dataset: str) -> list[dict]:
    """
    Obtiene la lista de recursos (archivos) de un dataset del portal.

    package_show recibe el identificador del dataset, que es estable. El
    nombre lleva tildes que el portal guarda con una codificación dañada.

    Args:
        sesion: Sesión HTTP.
        id_dataset: Identificador (UUID) del dataset en el portal.

    Returns:
        Los recursos del dataset tal como los devuelve la API.

    Raises:
        requests.HTTPError, requests.ConnectionError, requests.Timeout: Si la
            API no responde.
        ValueError: Si la API responde sin el dataset solicitado.
    """
    respuesta = sesion.get(
        f"{API_PORTAL}/package_show",
        params={"id": id_dataset},
        timeout=TIEMPO_ESPERA_API,
    )
    respuesta.raise_for_status()

    # DKAN devuelve el dataset dentro de una lista; si el id no existe, la
    # lista trae un objeto de error en lugar del dataset
    resultado = respuesta.json().get("result") or [{}]
    recursos = resultado[0].get("resources")
    if recursos is None:
        raise ValueError(f"La API no devolvió el dataset {id_dataset}: {resultado[0]}")
    return recursos


def seleccionar_archivos(recursos: list[dict], patron: str, max_cortes: int | None) -> list[dict]:
    """
    Filtra los recursos que son cortes mensuales y les asigna su periodo.

    El periodo (AAAAMM) se toma del nombre del archivo en la URL, que sigue
    un patrón fijo. El título del recurso se escribe a mano y puede variar.

    Args:
        recursos: Recursos del dataset.
        patron: Expresión regular con un grupo que captura el periodo AAAAMM.
        max_cortes: Si se indica, solo se conservan los cortes más recientes.

    Returns:
        Un diccionario por archivo con periodo, nombre, URL y tamaño
        publicado, ordenados por periodo. Si dos recursos apuntan al mismo
        periodo, queda el último publicado.
    """
    regex = re.compile(patron, re.IGNORECASE)
    por_periodo: dict[str, dict] = {}

    for recurso in recursos:
        url = recurso.get("url") or ""
        coincidencia = regex.search(url)
        if coincidencia:
            periodo = coincidencia.group(1)
            por_periodo[periodo] = {
                "Periodo": periodo,
                "Archivo": Path(url).name,
                "URL": url,
                "Tamanio_Publicado": recurso.get("size") or "",
            }

    archivos = [por_periodo[periodo] for periodo in sorted(por_periodo)]
    return archivos[-max_cortes:] if max_cortes else archivos


def descargar_archivo(sesion: requests.Session, url: str, destino: Path) -> tuple[str, int]:
    """
    Descarga un archivo si no existe en disco o si su tamaño cambió.

    El tamaño remoto sale de la cabecera Content-Length de una petición HEAD,
    que no transfiere el contenido. El archivo se escribe primero con extensión
    .parcial y se renombra al terminar: si la descarga se corta, no queda un
    archivo incompleto con el nombre definitivo que el ETL leería después.
    La descarga es por bloques, así la memoria usada no depende del tamaño
    del archivo.

    Args:
        sesion: Sesión HTTP.
        url: URL del archivo.
        destino: Ruta local del archivo.

    Returns:
        El estado ("DESCARGADO" o "SIN CAMBIOS") y el tamaño en bytes.

    Raises:
        requests.HTTPError, requests.ConnectionError, requests.Timeout: Si
            todos los intentos fallan.
    """
    cabecera = sesion.head(url, timeout=TIEMPO_ESPERA_API, allow_redirects=True)
    cabecera.raise_for_status()
    tamanio_remoto = int(cabecera.headers.get("Content-Length", -1))

    if destino.exists() and destino.stat().st_size == tamanio_remoto:
        return "SIN CAMBIOS", tamanio_remoto

    parcial = destino.with_suffix(destino.suffix + ".parcial")
    for intento in range(1, INTENTOS_DESCARGA + 1):
        try:
            with sesion.get(url, stream=True, timeout=TIEMPO_ESPERA_API) as respuesta:
                respuesta.raise_for_status()
                with open(parcial, "wb") as archivo:
                    for bloque in respuesta.iter_content(TAMANIO_BLOQUE_DESCARGA):
                        archivo.write(bloque)
        except ERRORES_RED:
            if intento == INTENTOS_DESCARGA:
                parcial.unlink(missing_ok=True)
                raise
            # Espera creciente (2 s, 4 s...) para no insistir sobre un
            # servidor que está respondiendo con errores
            time.sleep(2 ** intento)
        else:
            break

    parcial.replace(destino)
    return "DESCARGADO", destino.stat().st_size


def descargar_dataset(sesion: requests.Session, clave: str, dir_datos: Path) -> list[dict]:
    """
    Descarga los cortes de un dataset configurado en DATASETS_PORTAL.

    Args:
        sesion: Sesión HTTP.
        clave: Llave del dataset en DATASETS_PORTAL.
        dir_datos: Carpeta raíz de los datos crudos.

    Returns:
        Una fila de registro por archivo. Si la API no responde, una sola
        fila con el error.
    """
    config = DATASETS_PORTAL[clave]
    carpeta = dir_datos / config["carpeta"]
    carpeta.mkdir(parents=True, exist_ok=True)
    fecha_registro = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    try:
        recursos = consultar_recursos(sesion, config["id"])
    except (*ERRORES_RED, ValueError) as error:
        print(f"   {clave}: no se pudo consultar la API ({error}). Se usan los archivos locales.")
        return [{
            "Dataset": clave, "Periodo": "", "Archivo": "", "Estado": "ERROR API",
            "Bytes": 0, "Fecha_Registro": fecha_registro, "Detalle": str(error),
        }]

    archivos = seleccionar_archivos(recursos, config["patron"], config.get("max_cortes"))
    print(f"   {clave}: {len(archivos)} cortes publicados ({archivos[0]['Periodo']} a {archivos[-1]['Periodo']})")

    registro = []
    for archivo in archivos:
        try:
            estado, tamanio = descargar_archivo(sesion, archivo["URL"], carpeta / archivo["Archivo"])
            detalle = ""
        except ERRORES_RED as error:
            estado, tamanio, detalle = "ERROR", 0, str(error)
            print(f"   {archivo['Archivo']}: {error}")

        registro.append({
            "Dataset": clave, "Periodo": archivo["Periodo"], "Archivo": archivo["Archivo"],
            "Estado": estado, "Bytes": tamanio, "Fecha_Registro": fecha_registro, "Detalle": detalle,
        })
        if estado == "DESCARGADO":
            time.sleep(PAUSA_ENTRE_DESCARGAS)

    descargados = sum(fila["Estado"] == "DESCARGADO" for fila in registro)
    errores = sum(fila["Estado"] == "ERROR" for fila in registro)
    print(f"   {clave}: {descargados} descargados, {len(registro) - descargados - errores} sin cambios, {errores} con error")
    return registro


def descargar_datos(dir_datos: Path) -> pd.DataFrame:
    """
    Ejecuta la Fase 0: descarga los cortes de todos los datasets configurados.

    Args:
        dir_datos: Carpeta raíz de los datos crudos.

    Returns:
        Registro de descargas, con una fila por archivo.
    """
    print("\nFASE 0: descarga incremental desde datosabiertos.gob.pe")
    with crear_sesion() as sesion:
        registro = [
            fila
            for clave in DATASETS_PORTAL
            for fila in descargar_dataset(sesion, clave, dir_datos)
        ]
    return pd.DataFrame(registro)
