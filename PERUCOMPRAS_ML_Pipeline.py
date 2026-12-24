"""
PORTAFOLIO PERÚ COMPRAS - PIPELINE COMPLETO
Autor: Sandro Estanislao Tapia Acosta
Última actualización: 23/12/2026

Datasets: órdenes de compra de Catálogos Electrónicos (Perú Compras) y
padrón RUC (SUNAT), publicados en la Plataforma Nacional de Datos Abiertos.

Este script solo orquesta las fases: cada módulo de src/ calcula y devuelve
sus tablas o figuras, y aquí se decide en qué archivo se guardan.

Uso:
    python PERUCOMPRAS_ML_Pipeline.py               # descarga lo nuevo y ejecuta todo
    python PERUCOMPRAS_ML_Pipeline.py --sin-descarga  # usa solo los archivos locales
"""

import argparse
import os
import sys
import time

# joblib intenta contar los núcleos físicos con un comando del sistema que en
# Windows falla y llena la consola de advertencias. Solo respeta un límite menor
# a los núcleos lógicos, por eso se usa la mitad (los núcleos físicos cuando el
# procesador tiene hyperthreading).
os.environ.setdefault("LOKY_MAX_CPU_COUNT", str(max(1, (os.cpu_count() or 2) // 2)))

from src.almacenamiento import guardar_csv, guardar_figura, guardar_parquet
from src.anomalias import ejecutar_deteccion_anomalias
from src.configuracion import (
    CSV_CALIDAD_DATOS,
    CSV_CONCENTRACION_ANUAL,
    CSV_DEPENDENCIA,
    CSV_METRICAS_PRONOSTICO,
    CSV_PRONOSTICO,
    CSV_PRONOSTICO_TOTAL,
    CSV_REGISTRO_DESCARGAS,
    CSV_REGISTRO_LECTURA,
    CSV_RESUMEN_ANOMALIAS,
    CSV_RESUMEN_CATALOGOS,
    CSV_RESUMEN_REGIONAL,
    DIR_DATOS,
    DIR_ORDENES,
    DIR_PADRON,
    DIR_POWERBI,
    PARQUET_CONSOLIDADO,
    PARQUET_ENRIQUECIDO,
    PNG_ANOMALIAS,
    PNG_PRONOSTICO,
)
from src.dependencia import ejecutar_dependencia
from src.descarga import descargar_datos
from src.extraccion import extraer_ordenes
from src.metricas import ejecutar_metricas
from src.padron import enriquecer_con_padron
from src.powerbi import construir_modelo_estrella
from src.pronostico import ejecutar_pronostico
from src.transformacion import transformar_datos
from src.validacion import ErrorValidacionDatos


def leer_argumentos() -> argparse.Namespace:
    """Lee las opciones de la línea de comandos."""
    parser = argparse.ArgumentParser(description="Pipeline de órdenes de compra de Catálogos Electrónicos.")
    parser.add_argument(
        "--sin-descarga", action="store_true",
        help="No consulta el portal; trabaja con los archivos que ya están en Data/.",
    )
    return parser.parse_args()


def main(sin_descarga: bool = False) -> None:
    """
    Ejecuta las fases del pipeline en orden y guarda sus salidas.

    Args:
        sin_descarga: Si es True, omite la Fase 0 y usa los archivos locales.
    """
    inicio = time.perf_counter()

    # Fase 0: descarga incremental desde el portal de datos abiertos
    if not sin_descarga:
        guardar_csv(descargar_datos(DIR_DATOS), CSV_REGISTRO_DESCARGAS)

    # Fase 1: extracción, transformación y enriquecimiento con el padrón RUC
    df_archivos, registro_lectura = extraer_ordenes(DIR_ORDENES)
    guardar_csv(registro_lectura, CSV_REGISTRO_LECTURA)
    df, calidad = transformar_datos(df_archivos)
    del df_archivos  # libera las órdenes sin limpiar antes de cruzar con el padrón
    guardar_parquet(df, PARQUET_CONSOLIDADO)

    df, periodo_padron = enriquecer_con_padron(df, DIR_PADRON)
    guardar_csv(calidad, CSV_CALIDAD_DATOS)

    df, resumen_catalogos, concentracion_anual, resumen_regional = ejecutar_metricas(df)
    guardar_csv(resumen_catalogos, CSV_RESUMEN_CATALOGOS)
    guardar_csv(concentracion_anual, CSV_CONCENTRACION_ANUAL)
    guardar_csv(resumen_regional, CSV_RESUMEN_REGIONAL)

    # Fase 2: dependencia entre entidades y proveedores
    df, dependencia = ejecutar_dependencia(df)
    guardar_csv(dependencia, CSV_DEPENDENCIA)

    # Fase 3: órdenes atípicas
    df, resumen_anomalias, figura_anomalias = ejecutar_deteccion_anomalias(df)
    guardar_csv(resumen_anomalias, CSV_RESUMEN_ANOMALIAS)
    guardar_figura(figura_anomalias, PNG_ANOMALIAS)

    # Fase 4: pronóstico de la demanda
    pronostico, pronostico_total, metricas_pronostico, figura_pronostico = ejecutar_pronostico(df)
    guardar_csv(pronostico, CSV_PRONOSTICO)
    guardar_csv(pronostico_total, CSV_PRONOSTICO_TOTAL)
    guardar_csv(metricas_pronostico, CSV_METRICAS_PRONOSTICO)
    guardar_figura(figura_pronostico, PNG_PRONOSTICO)

    print("\nDATASET FINAL")
    guardar_parquet(df, PARQUET_ENRIQUECIDO)

    # Fase 5: modelo estrella para Power BI
    tablas = construir_modelo_estrella(
        df, resumen_catalogos, dependencia,
        pronostico, pronostico_total, metricas_pronostico, calidad,
    )
    for nombre_archivo, tabla in tablas.items():
        ruta = DIR_POWERBI / nombre_archivo
        if ruta.suffix == ".parquet":
            guardar_parquet(tabla, ruta)
        else:
            guardar_csv(tabla, ruta)

    print(f"\nPadrón RUC usado: {periodo_padron}")
    print(f"Pipeline completado en {time.perf_counter() - inicio:.1f} s")


if __name__ == "__main__":
    argumentos = leer_argumentos()
    try:
        main(sin_descarga=argumentos.sin_descarga)
    except (FileNotFoundError, ErrorValidacionDatos) as error:
        # Los errores de datos o de esquema se muestran como un mensaje claro.
        # Cualquier otra excepción conserva su traza porque indica un error de
        # programación.
        print(f"\nPipeline detenido: {error}")
        sys.exit(1)
