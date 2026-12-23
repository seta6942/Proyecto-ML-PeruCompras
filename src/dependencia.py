"""
Fase 2: dependencia entre entidades y proveedores.

Los catálogos tienen cientos de proveedores, pero cada entidad compra a unos
pocos. Esta fase mide, para cada entidad y catálogo, qué parte del gasto se
lleva su proveedor principal. Una participación muy alta y sostenida en
muchas órdenes es un caso para que un área de control lo revise. Puede venir
de poca competencia en la zona o de una preferencia que la entidad tendría
que justificar, y por sí sola no prueba una irregularidad.
"""

import pandas as pd

from src.configuracion import MIN_ORDENES_DEPENDENCIA, UMBRAL_DEPENDENCIA
from src.validacion import validar_columnas

COLUMNAS_ENTRADA = [
    "Orden", "Total", "Catalogo", "RUC_Entidad", "Entidad", "RUC_Proveedor", "Proveedor_ID", "Proveedor_Rotulo",
]
PAR = ["RUC_Entidad", "Catalogo"]


def calcular_participaciones(df: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula la participación de cada proveedor en el gasto de cada entidad y
    catálogo.

    Args:
        df: Órdenes con catálogo, entidad y proveedor.

    Returns:
        Una fila por entidad, catálogo y proveedor con su monto, sus órdenes
        y su participación en el monto del par entidad-catálogo.
    """
    ventas = (
        df.groupby(PAR + ["RUC_Proveedor"], observed=True)
        .agg(Monto=("Total", "sum"), Ordenes=("Orden", "size"))
        .reset_index()
    )
    ventas["Participacion"] = ventas["Monto"] / ventas.groupby(PAR, observed=True)["Monto"].transform("sum")
    return ventas


def resumir_pares(df: pd.DataFrame, ventas: pd.DataFrame) -> pd.DataFrame:
    """
    Resume cada par entidad-catálogo con su proveedor principal.

    Args:
        df: Órdenes, para recuperar los nombres de entidades y proveedores.
        ventas: Participaciones de calcular_participaciones.

    Returns:
        Una fila por par entidad-catálogo con órdenes, monto, proveedores,
        proveedor principal, su participación, el HHI del par y la marca de
        dependencia alta (solo para pares con al menos
        MIN_ORDENES_DEPENDENCIA órdenes).
    """
    ventas = ventas.assign(Participacion_Cuadrado=ventas["Participacion"] ** 2)
    pares = ventas.groupby(PAR, observed=True).agg(
        Ordenes=("Ordenes", "sum"),
        Monto=("Monto", "sum"),
        Proveedores=("RUC_Proveedor", "size"),
        HHI_Entidad=("Participacion_Cuadrado", "sum"),
    )

    # idxmax devuelve la fila del proveedor con mayor participación de cada
    # par en una sola pasada, sin ordenar las participaciones
    principal = ventas.loc[ventas.groupby(PAR, observed=True)["Participacion"].idxmax()].set_index(PAR)
    pares["RUC_Proveedor_Principal"] = principal["RUC_Proveedor"]
    pares["Participacion_Principal"] = principal["Participacion"]
    pares["Ordenes_Principal"] = principal["Ordenes"]
    pares = pares.reset_index()

    # El proveedor principal se publica con su identificador y rótulo, que
    # no exponen el nombre ni el RUC de una persona natural
    nombres_entidad = df[["RUC_Entidad", "Entidad"]].drop_duplicates("RUC_Entidad").set_index("RUC_Entidad")["Entidad"]
    publicables = df[["RUC_Proveedor", "Proveedor_ID", "Proveedor_Rotulo"]].drop_duplicates("RUC_Proveedor").set_index("RUC_Proveedor")
    pares["Entidad"] = pares["RUC_Entidad"].map(nombres_entidad).astype(object)
    pares["Proveedor_ID_Principal"] = pares["RUC_Proveedor_Principal"].map(publicables["Proveedor_ID"]).astype(object)
    pares["Proveedor_Principal"] = pares["RUC_Proveedor_Principal"].map(publicables["Proveedor_Rotulo"]).astype(object)

    # Se clasifica sobre la participación ya redondeada: un par publicado
    # con 80.0% queda marcado igual que en la tabla y en el histograma
    pares = pares.round({"Monto": 2, "Participacion_Principal": 4, "HHI_Entidad": 4})
    pares["Evaluable"] = (pares["Ordenes"] >= MIN_ORDENES_DEPENDENCIA).astype(int)
    pares["Dependencia_Alta"] = (
        (pares["Evaluable"] == 1) & (pares["Participacion_Principal"] >= UMBRAL_DEPENDENCIA)
    ).astype(int)
    return pares


def marcar_ordenes(df: pd.DataFrame, ventas: pd.DataFrame, pares: pd.DataFrame) -> pd.DataFrame:
    """
    Lleva a cada orden la participación de su proveedor en la entidad y si
    pertenece a una relación de dependencia alta.

    Args:
        df: Órdenes.
        ventas: Participaciones por entidad, catálogo y proveedor.
        pares: Resumen por par entidad-catálogo.

    Returns:
        El dataset con Participacion_Proveedor_Entidad, Par_Evaluable (1 si
        el par entidad-catálogo tiene al menos MIN_ORDENES_DEPENDENCIA
        órdenes) y Proveedor_Dominante (1 si la orden es del proveedor
        principal de un par con dependencia alta).
    """
    # Se busca cada orden por su tupla (entidad, catálogo, proveedor) en un
    # índice, sin el merge, que copiaría todas las columnas de df
    llave = PAR + ["RUC_Proveedor"]
    claves_ordenes = pd.MultiIndex.from_frame(df[llave].astype(object))
    participacion = ventas.astype({"Catalogo": object}).set_index(llave)["Participacion"]
    df["Participacion_Proveedor_Entidad"] = pd.Series(
        claves_ordenes.map(participacion), index=df.index, dtype=float,
    ).round(4)

    evaluables = pares.loc[pares["Evaluable"] == 1, PAR].astype(object)
    df["Par_Evaluable"] = pd.MultiIndex.from_frame(df[PAR].astype(object)).isin(
        set(evaluables.itertuples(index=False, name=None))
    ).astype(int)

    dominantes = pares.loc[pares["Dependencia_Alta"] == 1, PAR + ["RUC_Proveedor_Principal"]].astype(object)
    claves_dominantes = set(dominantes.itertuples(index=False, name=None))
    df["Proveedor_Dominante"] = claves_ordenes.isin(claves_dominantes).astype(int)
    return df


def ejecutar_dependencia(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Ejecuta la Fase 2.

    Args:
        df: Órdenes con métricas.

    Returns:
        El dataset con la participación de cada proveedor en su entidad y el
        resumen por par entidad-catálogo.

    Raises:
        ErrorValidacionDatos: Si faltan columnas de entrada.
    """
    print("\nFASE 2: dependencia entre entidades y proveedores")
    validar_columnas(df, COLUMNAS_ENTRADA, "Dependencia")

    ventas = calcular_participaciones(df)
    pares = resumir_pares(df, ventas)
    df = marcar_ordenes(df, ventas, pares)

    evaluables = pares[pares["Evaluable"] == 1]
    dependientes = evaluables[evaluables["Dependencia_Alta"] == 1]
    print(
        f"   Pares entidad-catálogo con al menos {MIN_ORDENES_DEPENDENCIA} órdenes: {len(evaluables):,}. "
        f"Con un proveedor que concentra {UMBRAL_DEPENDENCIA:.0%} o más del gasto: "
        f"{len(dependientes):,} ({len(dependientes) / len(evaluables):.1%})"
    )
    print(
        f"   Monto de esos pares: S/ {dependientes['Monto'].sum() / 1e6:,.1f} millones "
        f"({dependientes['Monto'].sum() / evaluables['Monto'].sum():.1%} del monto evaluable)"
    )
    columnas = [
        "RUC_Entidad", "Entidad", "Catalogo", "Ordenes", "Monto", "Proveedores", "HHI_Entidad",
        "Proveedor_ID_Principal", "Proveedor_Principal", "Participacion_Principal", "Ordenes_Principal",
        "Evaluable", "Dependencia_Alta",
    ]
    return df, pares.sort_values("Monto", ascending=False)[columnas].reset_index(drop=True)
