"""
Fase 1b: transformación y estandarización de las órdenes de compra.

Limpia los textos, convierte fechas y montos, separa el catálogo del código
del acuerdo marco, valida los RUC y deja un registro por orden. Cada problema
de calidad encontrado queda en un reporte con las filas afectadas y el
tratamiento aplicado.
"""

import numpy as np
import pandas as pd

from src.configuracion import (
    COLS_CATEGORICAS,
    COLS_FECHAS,
    COLS_MONTOS,
    COLS_REQUERIDAS,
    COLS_TEXTO_NORMALIZADO,
    LLAVE_ORDEN,
    PREFIJO_ID_PERSONA_NATURAL,
    ROTULO_PERSONA_NATURAL,
    TIPO_PERSONA_JURIDICA,
    TIPO_PERSONA_OTRO,
    TIPO_PERSONA_POR_PREFIJO,
    TOLERANCIA_TOTAL,
    UMBRAL_NULOS,
)
from src.limpieza import (
    FORMATO_FECHA_ISO,
    convertir_a_categoria,
    convertir_fechas,
    convertir_montos,
    limpiar_espacios,
    normalizar_texto,
    separar_acuerdo_marco,
    validar_digito_ruc,
)
from src.validacion import validar_columnas, validar_llave_unica, validar_sin_nulos

# La URL de la orden digitalizada repite la información de URL_Orden y es la
# columna de texto más larga; no se usa en el análisis. Acuerdo_Marco se
# reemplaza por Codigo_Acuerdo y Catalogo al normalizar los catálogos.
COLS_SIN_USO = ["URL_Orden_Digitalizada"]


class ReporteCalidad:
    """
    Acumula los problemas de calidad detectados durante la transformación.

    Cada chequeo registra cuántas filas afecta y qué se hizo con ellas, de
    modo que el reporte final explica cada diferencia entre los datos crudos
    y el dataset consolidado.
    """

    def __init__(self, total_filas: int) -> None:
        self.total_filas = total_filas
        self.filas: list[dict] = []

    def registrar(self, chequeo: str, afectadas: int, tratamiento: str, unidad: str = "filas") -> None:
        """
        Agrega un chequeo al reporte y lo muestra en consola si afecta filas.

        Args:
            chequeo: Descripción del problema revisado.
            afectadas: Número de filas (u otra unidad) con el problema.
            tratamiento: Acción aplicada.
            unidad: Qué se cuenta. El porcentaje sobre el total de filas solo
                se calcula cuando se cuentan filas.
        """
        porcentaje = afectadas / self.total_filas if unidad == "filas" and self.total_filas else None
        self.filas.append({
            "Chequeo": chequeo, "Afectados": afectadas, "Unidad": unidad,
            "Porcentaje_Filas": round(porcentaje, 6) if porcentaje is not None else None,
            "Tratamiento": tratamiento,
        })
        if afectadas:
            proporcion = f" ({porcentaje:.2%})" if porcentaje is not None else ""
            print(f"   {chequeo}: {afectadas:,} {unidad}{proporcion}. {tratamiento}")

    def como_tabla(self) -> pd.DataFrame:
        """Devuelve el reporte como DataFrame."""
        return pd.DataFrame(self.filas)


def limpiar_textos(df: pd.DataFrame, reporte: ReporteCalidad) -> pd.DataFrame:
    """
    Quita tabulaciones y espacios sobrantes de todas las columnas de texto.

    Args:
        df: Órdenes concatenadas, todas las columnas como texto.
        reporte: Reporte de calidad.

    Returns:
        El dataset con los textos limpios.
    """
    columnas = [col for col in df.columns if df[col].dtype == object]

    # Basta revisar una columna con tabulaciones frecuentes para dimensionar
    # el problema; la limpieza se aplica a todas
    con_tabulacion = df["Estado_Orden"].str.startswith("\t", na=False).sum()
    for col in columnas:
        df[col] = limpiar_espacios(df[col])

    reporte.registrar(
        "Celdas que empiezan con tabulación (columna Estado_Orden)", int(con_tabulacion),
        "Se quitan tabulaciones y espacios sobrantes en todas las columnas de texto.",
    )
    return df


def depurar_columnas(df: pd.DataFrame) -> pd.DataFrame:
    """
    Descarta columnas casi vacías o sin uso analítico.

    Una columna con más de UMBRAL_NULOS de nulos no aporta información a los
    modelos ni al dashboard. Las columnas requeridas se conservan siempre.

    Args:
        df: Órdenes con textos limpios.

    Returns:
        El dataset sin las columnas descartadas.
    """
    proporcion_nulos = df.isna().mean()
    casi_vacias = [
        col for col in df.columns
        if col not in COLS_REQUERIDAS and proporcion_nulos[col] > UMBRAL_NULOS
    ]
    descartables = casi_vacias + [col for col in COLS_SIN_USO if col in df.columns]

    if casi_vacias:
        detalle = {col: f"{proporcion_nulos[col]:.1%}" for col in casi_vacias}
        print(f"   Columnas descartadas por superar {UMBRAL_NULOS:.0%} de nulos: {detalle}")
    return df.drop(columns=descartables)


def estandarizar_fechas(df: pd.DataFrame, reporte: ReporteCalidad) -> pd.DataFrame:
    """
    Convierte las fechas a datetime y agrega el periodo de formalización.

    El periodo (AAAAMM) es el mes en que la entidad aceptó la orden. Casi
    siempre coincide con el mes del archivo; si no, la orden se registró
    tarde y se cuenta en su mes real.

    Args:
        df: Órdenes con textos limpios.
        reporte: Reporte de calidad.

    Returns:
        El dataset con las fechas como datetime y las columnas Periodo,
        Anio, Mes, Registro_Tardio y Dias_Hasta_Ultimo_Estado.
    """
    for col in COLS_FECHAS:
        if col not in df.columns:
            df[col] = pd.NaT
            continue
        tenia_valor = df[col].notna()
        df[col], conteo_formatos = convertir_fechas(df[col])
        reporte.registrar(
            f"Fechas de {col} en un formato distinto a AAAA-MM-DD hh:mm:ss",
            sum(n for formato, n in conteo_formatos.items() if formato != FORMATO_FECHA_ISO),
            "Se convierten con el formato día/mes/año que corresponde.",
        )
        reporte.registrar(
            f"Fechas no reconocidas en {col}", int((tenia_valor & df[col].isna()).sum()),
            "Quedan como fecha faltante.",
        )

    df["Periodo"] = df["Fecha_Formalizacion"].dt.strftime("%Y%m")
    df["Anio"] = df["Fecha_Formalizacion"].dt.year.astype("Int64")
    df["Mes"] = df["Fecha_Formalizacion"].dt.month.astype("Int64")

    df["Registro_Tardio"] = (df["Periodo"] != df["Periodo_Archivo"]).astype(int)
    reporte.registrar(
        "Órdenes publicadas en un mes posterior al de su formalización", int(df["Registro_Tardio"].sum()),
        "Se asignan al mes de su fecha de formalización.",
    )

    # Se comparan solo las fechas: la formalización se registra a las 00:00 y
    # el último estado con hora, lo que restaría un día a cambios del mismo día
    dias = (df["Fecha_Ultimo_Estado"].dt.normalize() - df["Fecha_Formalizacion"].dt.normalize()).dt.days
    invertidas = dias < 0
    reporte.registrar(
        "Fecha del último estado anterior a la formalización", int(invertidas.sum()),
        "Los días hasta el último estado se dejan vacíos.",
    )
    df["Dias_Hasta_Ultimo_Estado"] = dias.where(~invertidas)
    return df


def limpiar_montos(df: pd.DataFrame, reporte: ReporteCalidad) -> pd.DataFrame:
    """
    Convierte los montos a float y comprueba que Sub_Total + IGV = Total.

    Args:
        df: Órdenes con fechas estandarizadas.
        reporte: Reporte de calidad.

    Returns:
        El dataset con montos numéricos, la tasa de IGV aplicada y la marca de
        órdenes sin IGV.
    """
    for col in COLS_MONTOS:
        df[col], camino_lento = convertir_montos(df[col])
        reporte.registrar(
            f"Montos de {col} con formato no estándar", camino_lento,
            "Se interpretan separadores de miles y coma decimal.",
        )
        reporte.registrar(
            f"Montos de {col} sin número reconocible", int(df[col].isna().sum()),
            "Quedan como monto faltante.",
        )

    diferencia = (df["Sub_Total"] + df["IGV"] - df["Total"]).abs()
    reporte.registrar(
        f"Sub_Total + IGV difiere de Total en más de S/ {TOLERANCIA_TOTAL}", int((diferencia > TOLERANCIA_TOTAL).sum()),
        "Se conserva Total, que es el monto que paga la entidad.",
    )
    reporte.registrar(
        "Órdenes con total igual o menor a cero", int((df["Total"] <= 0).sum()),
        "Se conservan; quedan excluidas de los modelos que usan logaritmos.",
    )

    # La Amazonía tiene exoneración de IGV, por eso hay órdenes con IGV cero
    df["Tasa_IGV"] = (df["IGV"] / df["Sub_Total"].replace(0, np.nan)).round(4)
    df["Sin_IGV"] = (df["IGV"] == 0).astype(int)
    return df


def normalizar_catalogos(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normaliza los textos categóricos y separa el código del acuerdo marco.

    La versión normalizada (mayúsculas, sin tildes) sirve como llave. Para los
    rótulos del dashboard se guarda el nombre del catálogo con tildes, el más
    frecuente entre sus variantes.

    Args:
        df: Órdenes con textos limpios.

    Returns:
        El dataset con Codigo_Acuerdo, Catalogo y Catalogo_Nombre.
    """
    nombre_original = separar_acuerdo_marco(df["Acuerdo_Marco"].str.upper())["Catalogo"]

    for col in COLS_TEXTO_NORMALIZADO:
        df[col] = normalizar_texto(df[col])

    df[["Codigo_Acuerdo", "Catalogo"]] = separar_acuerdo_marco(df["Acuerdo_Marco"])

    # value_counts ordena de mayor a menor frecuencia; drop_duplicates deja la
    # variante más frecuente de cada catálogo
    variantes = (
        pd.DataFrame({"Catalogo": df["Catalogo"], "Nombre": nombre_original})
        .value_counts()
        .reset_index()
        .drop_duplicates("Catalogo")
    )
    df["Catalogo_Nombre"] = df["Catalogo"].map(dict(zip(variantes["Catalogo"], variantes["Nombre"])))

    print(
        f"   Acuerdos marco: {df['Acuerdo_Marco'].nunique()} variantes, "
        f"{df['Codigo_Acuerdo'].nunique()} ediciones, {df['Catalogo'].nunique()} catálogos"
    )
    return df.drop(columns="Acuerdo_Marco")


def unificar_nombres(df: pd.DataFrame, reporte: ReporteCalidad) -> pd.DataFrame:
    """
    Asigna a cada RUC un solo nombre: el de su orden más reciente.

    Una entidad puede figurar con varios nombres (cambios de denominación,
    abreviaturas). La llave de entidades y proveedores es el RUC; el nombre
    vigente se usa solo como rótulo. Se ordena una vez por fecha y
    drop_duplicates toma la primera fila de cada RUC.

    Args:
        df: Órdenes con fechas estandarizadas.
        reporte: Reporte de calidad.

    Returns:
        El dataset con los nombres de entidad y proveedor unificados.
    """
    ordenado = df.sort_values("Fecha_Formalizacion", ascending=False, kind="stable")

    for col_ruc, col_nombre in [("RUC_Entidad", "Entidad"), ("RUC_Proveedor", "Proveedor")]:
        con_varios = int((df.groupby(col_ruc)[col_nombre].nunique() > 1).sum())
        reporte.registrar(
            f"RUC de {col_nombre.lower()} con más de un nombre", con_varios,
            "Se usa el nombre de la orden más reciente.", unidad="RUC",
        )
        vigente = ordenado.drop_duplicates(col_ruc).set_index(col_ruc)[col_nombre]
        df[col_nombre] = df[col_ruc].map(vigente)

    return df


def validar_ruc(df: pd.DataFrame, reporte: ReporteCalidad) -> pd.DataFrame:
    """
    Valida el dígito verificador de los RUC y clasifica a los proveedores.

    Args:
        df: Órdenes con textos limpios.
        reporte: Reporte de calidad.

    Returns:
        El dataset con RUC_Proveedor_Valido, RUC_Entidad_Valido y
        Tipo_Persona (natural o jurídica según el prefijo del RUC).
    """
    for col in ["RUC_Proveedor", "RUC_Entidad"]:
        df[f"{col}_Valido"] = validar_digito_ruc(df[col]).astype(int)
        reporte.registrar(
            f"{col} con dígito verificador inválido", int((df[f"{col}_Valido"] == 0).sum()),
            "Se conservan y se marcan; no se cruzan con el padrón.",
        )

    df["Tipo_Persona"] = df["RUC_Proveedor"].str[:2].map(TIPO_PERSONA_POR_PREFIJO).fillna(TIPO_PERSONA_OTRO)
    return df


def seudonimizar_personas_naturales(df: pd.DataFrame, reporte: ReporteCalidad) -> pd.DataFrame:
    """
    Asigna un identificador y un rótulo publicables a cada proveedor.

    Las personas jurídicas conservan su RUC y su razón social. Las demás
    reciben un número correlativo según la fecha de su primera orden: así un
    proveedor conserva su número cuando se agregan meses nuevos, y en las
    salidas no aparecen su nombre ni su RUC, que contiene su DNI.

    Args:
        df: Órdenes con Tipo_Persona.
        reporte: Reporte de calidad.

    Returns:
        El dataset con Proveedor_ID y Proveedor_Rotulo.
    """
    primera_orden = df.groupby("RUC_Proveedor")["Fecha_Formalizacion"].min()
    tipo = df.drop_duplicates("RUC_Proveedor").set_index("RUC_Proveedor")["Tipo_Persona"]
    naturales = primera_orden[tipo.reindex(primera_orden.index) != TIPO_PERSONA_JURIDICA]
    naturales = naturales.reset_index().sort_values(["Fecha_Formalizacion", "RUC_Proveedor"])["RUC_Proveedor"]

    correlativo = pd.Series(range(1, len(naturales) + 1), index=naturales.to_numpy())
    ancho = len(str(len(naturales)))
    identificador = PREFIJO_ID_PERSONA_NATURAL + correlativo.astype(str).str.zfill(ancho)
    rotulo = ROTULO_PERSONA_NATURAL + " " + correlativo.astype(str).str.zfill(ancho)

    es_natural = df["RUC_Proveedor"].isin(correlativo.index)
    df["Proveedor_ID"] = df["RUC_Proveedor"].map(identificador).where(es_natural, df["RUC_Proveedor"])
    df["Proveedor_Rotulo"] = df["RUC_Proveedor"].map(rotulo).where(es_natural, df["Proveedor"])
    reporte.registrar(
        "Proveedores que no son persona jurídica", len(correlativo),
        "Nombre y RUC reemplazados por un seudónimo en las salidas publicables.", unidad="RUC",
    )
    return df


def deduplicar_ordenes(df: pd.DataFrame, reporte: ReporteCalidad) -> pd.DataFrame:
    """
    Conserva un solo registro por orden, priorizando el archivo más reciente.

    Hoy cada orden aparece en un solo archivo, pero si Perú Compras vuelve a
    publicar un mes con estados actualizados, la misma orden llegaría dos
    veces. Se ordena por fecha de proceso y drop_duplicates conserva la
    primera fila de cada orden.

    Args:
        df: Órdenes transformadas.
        reporte: Reporte de calidad.

    Returns:
        Un registro por orden.

    Raises:
        ErrorValidacionDatos: Si el resultado queda vacío o con órdenes
            repetidas.
    """
    repetidas = int(df[LLAVE_ORDEN].duplicated().sum())
    reporte.registrar(
        "Órdenes repetidas entre archivos", repetidas,
        "Se conserva la del archivo con fecha de proceso más reciente.",
    )

    df_unico = (
        df.sort_values("Fecha_Proceso", ascending=False, kind="stable")
        .drop_duplicates(subset=LLAVE_ORDEN, keep="first")
        .sort_values(["Fecha_Formalizacion", LLAVE_ORDEN], kind="stable")
        .reset_index(drop=True)
    )
    validar_llave_unica(df_unico, LLAVE_ORDEN)
    return df_unico


def transformar_datos(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Ejecuta la transformación completa de las órdenes concatenadas.

    Args:
        df: Órdenes concatenadas por la extracción.

    Returns:
        El dataset consolidado (un registro por orden) y el reporte de
        calidad de datos.

    Raises:
        ErrorValidacionDatos: Si faltan columnas requeridas, quedan órdenes
            repetidas o faltan valores en las columnas clave.
    """
    validar_columnas(
        df, COLS_REQUERIDAS, "ETL",
        sugerencia="Revisar MAPEO_COLUMNAS en src/configuracion.py.",
    )
    reporte = ReporteCalidad(len(df))

    df = limpiar_textos(df, reporte)
    df = depurar_columnas(df)
    df = estandarizar_fechas(df, reporte)
    df = limpiar_montos(df, reporte)
    df = normalizar_catalogos(df)
    df = unificar_nombres(df, reporte)
    df = validar_ruc(df, reporte)
    df = deduplicar_ordenes(df, reporte)
    df = seudonimizar_personas_naturales(df, reporte)

    validar_sin_nulos(df, [LLAVE_ORDEN, "RUC_Proveedor", "RUC_Entidad", "Fecha_Formalizacion", "Total"], "ETL")

    memoria_antes = df.memory_usage(deep=True).sum()
    df = convertir_a_categoria(df, COLS_CATEGORICAS)
    print(f"   Memoria del dataset: {memoria_antes / 1e6:,.0f} MB -> {df.memory_usage(deep=True).sum() / 1e6:,.0f} MB con columnas categóricas")

    print(
        f"   Órdenes únicas: {len(df):,} | Entidades: {df['RUC_Entidad'].nunique():,} | "
        f"Proveedores: {df['RUC_Proveedor'].nunique():,} | Monto total: S/ {df['Total'].sum() / 1e6:,.1f} millones"
    )
    return df, reporte.como_tabla()
