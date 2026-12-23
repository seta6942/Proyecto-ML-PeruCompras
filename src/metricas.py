"""
Métricas de mercado y territoriales.

Mide qué tan concentrado está cada catálogo entre sus proveedores (índice de
Herfindahl-Hirschman y razón CR4), ubica cada compra en su departamento y
macrorregión, y calcula qué parte del gasto se queda en proveedores del mismo
departamento que la entidad (compra local).

Todas las agrupaciones usan observed=True porque varias llaves son
categóricas: sin él, pandas 1.x crearía una fila por cada combinación posible
de categorías aunque no exista en los datos.
"""

import numpy as np
import pandas as pd

from src.configuracion import (
    AMBITO_LIMA,
    AMBITO_REGIONES,
    MACRORREGIONES,
    N_PROVEEDORES_CR,
    NIVELES_CONCENTRACION,
    REGION_NO_DETERMINADA,
    UMBRAL_HHI_ALTO,
    UMBRAL_HHI_MODERADO,
)
from src.validacion import validar_columnas

COLUMNAS_ENTRADA = [
    "Orden", "Total", "Anio", "Periodo", "Fecha_Formalizacion", "Catalogo", "RUC_Proveedor", "Proveedor_ID",
    "Proveedor_Rotulo", "RUC_Entidad",
    "Departamento_Entidad", "Provincia_Entidad", "Departamento_Proveedor",
]

# Para la compra local, el Callao cuenta como parte de Lima
TERRITORIO_COMPARTIDO = {"CALLAO": "LIMA"}

# Departamento -> macrorregión, invertido una vez para no recorrer las listas
MACRORREGION_POR_DEPARTAMENTO = {
    departamento: macrorregion
    for macrorregion, departamentos in MACRORREGIONES.items()
    for departamento in departamentos
}


def ubicar_compras(df: pd.DataFrame) -> pd.DataFrame:
    """
    Asigna a cada orden la región, el ámbito y la macrorregión de la entidad,
    y marca si el proveedor es del mismo departamento.

    - Region: departamento de la entidad según el padrón RUC.
    - Ambito: Lima Metropolitana (provincia de Lima y Callao) o el resto del
      país, que incluye las demás provincias del departamento de Lima.
    - Compra_Local: 1 si proveedor y entidad están en el mismo departamento,
      0 si están en departamentos distintos y vacío si falta alguno. Lima y
      Callao cuentan como un solo territorio: forman una misma área
      metropolitana y, separados, casi ninguna compra del Callao sería local.

    Args:
        df: Órdenes enriquecidas con el padrón.

    Returns:
        El dataset con Region, Region_Proveedor, Ambito, Macrorregion y
        Compra_Local.
    """
    region = df["Departamento_Entidad"].astype(object)
    region_proveedor = df["Departamento_Proveedor"].astype(object)

    es_lima_metropolitana = (region == "CALLAO") | (df["Provincia_Entidad"].astype(object) == "LIMA")
    df["Ambito"] = np.select(
        [region.isna(), es_lima_metropolitana],
        [REGION_NO_DETERMINADA, AMBITO_LIMA],
        default=AMBITO_REGIONES,
    )
    df["Macrorregion"] = region.map(MACRORREGION_POR_DEPARTAMENTO).fillna(REGION_NO_DETERMINADA)

    ambos_conocidos = region.notna() & region_proveedor.notna()
    territorio = region.replace(TERRITORIO_COMPARTIDO)
    territorio_proveedor = region_proveedor.replace(TERRITORIO_COMPARTIDO)
    df["Compra_Local"] = (territorio == territorio_proveedor).astype(float).where(ambos_conocidos)

    df["Region"] = region.fillna(REGION_NO_DETERMINADA)
    df["Region_Proveedor"] = region_proveedor.fillna(REGION_NO_DETERMINADA)
    for col in ["Ambito", "Macrorregion", "Region", "Region_Proveedor"]:
        df[col] = df[col].astype("category")

    gasto_local = df.loc[df["Compra_Local"] == 1, "Total"].sum() / df.loc[ambos_conocidos, "Total"].sum()
    print(f"   Gasto en proveedores del mismo departamento que la entidad: {gasto_local:.1%}")
    return df


def clasificar_concentracion(hhi: pd.Series) -> pd.Series:
    """
    Clasifica un índice HHI según los umbrales de las guías del DOJ y la FTC.

    Args:
        hhi: Índice de Herfindahl-Hirschman en escala 0 a 1.

    Returns:
        "NO CONCENTRADO", "MODERADO" o "ALTO".
    """
    return pd.cut(
        hhi,
        bins=[-np.inf, UMBRAL_HHI_MODERADO, UMBRAL_HHI_ALTO, np.inf],
        labels=NIVELES_CONCENTRACION,
        right=False,
    ).astype(object)


def calcular_concentracion(df: pd.DataFrame, grupo: list[str]) -> pd.DataFrame:
    """
    Calcula la concentración de proveedores dentro de cada grupo.

    El HHI es la suma de los cuadrados de la participación de cada proveedor
    en el monto del grupo: vale 1 si un solo proveedor vende todo y 1/n si n
    proveedores se reparten el monto por igual. CR4 es la participación de
    los cuatro proveedores con más ventas.

    Todo se calcula con agrupaciones vectorizadas: una suma por proveedor y
    grupo, un ordenamiento de esas sumas (hay muchos menos pares
    grupo-proveedor que órdenes) y un acumulado por grupo. Usar nlargest
    dentro de un apply llamaría a Python una vez por grupo.

    Args:
        df: Órdenes con Total y RUC_Proveedor.
        grupo: Columnas que definen el mercado (por ejemplo, catálogo y año).

    Returns:
        Una fila por grupo con Proveedores, HHI, CR4, Participacion_Lider,
        Proveedor_ID_Lider, Proveedor_Lider y Nivel_Concentracion.
    """
    ventas = (
        df.groupby(grupo + ["RUC_Proveedor"], observed=True)["Total"].sum()
        .reset_index(name="Monto_Proveedor")
    )
    ventas["Participacion"] = ventas["Monto_Proveedor"] / ventas.groupby(grupo, observed=True)["Monto_Proveedor"].transform("sum")
    ventas["Participacion_Cuadrado"] = ventas["Participacion"] ** 2
    ventas = ventas.sort_values(grupo + ["Participacion"], ascending=[True] * len(grupo) + [False])
    ventas["Posicion"] = ventas.groupby(grupo, observed=True).cumcount()

    resumen = ventas.groupby(grupo, observed=True).agg(
        Proveedores=("RUC_Proveedor", "size"),
        HHI=("Participacion_Cuadrado", "sum"),
    )
    resumen["CR4"] = ventas[ventas["Posicion"] < N_PROVEEDORES_CR].groupby(grupo, observed=True)["Participacion"].sum()

    lideres = ventas[ventas["Posicion"] == 0].set_index(grupo)
    resumen["Participacion_Lider"] = lideres["Participacion"]
    # El líder se publica con su identificador y rótulo, que no exponen el
    # nombre ni el RUC de una persona natural
    publicables = df[["RUC_Proveedor", "Proveedor_ID", "Proveedor_Rotulo"]].drop_duplicates("RUC_Proveedor").set_index("RUC_Proveedor")
    resumen["Proveedor_ID_Lider"] = lideres["RUC_Proveedor"].map(publicables["Proveedor_ID"]).astype(object)
    resumen["Proveedor_Lider"] = lideres["RUC_Proveedor"].map(publicables["Proveedor_Rotulo"]).astype(object)
    resumen["Nivel_Concentracion"] = clasificar_concentracion(resumen["HHI"])
    return resumen.round({"HHI": 4, "CR4": 4, "Participacion_Lider": 4}).reset_index()


def resumir_catalogos(df: pd.DataFrame) -> pd.DataFrame:
    """
    Resume cada catálogo en todo el periodo: tamaño, alcance y concentración.

    Args:
        df: Órdenes ubicadas.

    Returns:
        Una fila por catálogo, ordenada por monto.
    """
    base = df.groupby("Catalogo", observed=True).agg(
        Ordenes=("Orden", "size"),
        Monto=("Total", "sum"),
        Ticket_Mediano=("Total", "median"),
        Entidades=("RUC_Entidad", "nunique"),
        Meses_Con_Compras=("Periodo", "nunique"),
        Primera_Compra=("Fecha_Formalizacion", "min"),
        Ultima_Compra=("Fecha_Formalizacion", "max"),
    )
    # Periodo es categórico sin orden y no admite min ni max; se usan las fechas
    for col in ["Primera_Compra", "Ultima_Compra"]:
        base[col] = base[col].dt.strftime("%Y-%m")
    nombres = df[["Catalogo", "Catalogo_Nombre"]].drop_duplicates("Catalogo").set_index("Catalogo")["Catalogo_Nombre"]
    base.insert(0, "Catalogo_Nombre", nombres.reindex(base.index).astype(object))
    local = df[df["Compra_Local"].notna()]
    base["Porcentaje_Compra_Local"] = (
        local["Total"].where(local["Compra_Local"] == 1, 0).groupby(local["Catalogo"], observed=True).sum()
        / local.groupby("Catalogo", observed=True)["Total"].sum()
    )
    base["Participacion_Monto"] = base["Monto"] / base["Monto"].sum()

    # El HHI nacional subestima la concentración, porque una entidad de Puno
    # compra a los proveedores que atienden su departamento, que son menos que
    # los del país. HHI_Regional promedia el HHI de cada departamento
    # ponderado por su monto.
    regional = calcular_concentracion(df, ["Catalogo", "Region"])
    regional["Monto"] = regional.set_index(["Catalogo", "Region"]).index.map(
        df.groupby(["Catalogo", "Region"], observed=True)["Total"].sum()
    )
    regional["HHI_Ponderado"] = regional["HHI"] * regional["Monto"]
    agregado = regional.groupby("Catalogo", observed=True)[["HHI_Ponderado", "Monto"]].sum()
    base["HHI_Regional"] = agregado["HHI_Ponderado"] / agregado["Monto"]
    base["Nivel_Concentracion_Regional"] = clasificar_concentracion(base["HHI_Regional"])

    resumen = base.reset_index().merge(calcular_concentracion(df, ["Catalogo"]), on="Catalogo")
    return resumen.sort_values("Monto", ascending=False).round(4).reset_index(drop=True)


def resumir_regiones(df: pd.DataFrame) -> pd.DataFrame:
    """
    Resume las compras por departamento de la entidad.

    Args:
        df: Órdenes ubicadas.

    Returns:
        Una fila por departamento con órdenes, monto, entidades, proveedores,
        participación nacional, compra local y parte del monto vendida por
        proveedores de Lima o Callao.
    """
    resumen = df.groupby("Region", observed=True).agg(
        Ordenes=("Orden", "size"),
        Monto=("Total", "sum"),
        Entidades=("RUC_Entidad", "nunique"),
        Proveedores=("RUC_Proveedor", "nunique"),
    )
    resumen["Participacion_Monto"] = resumen["Monto"] / resumen["Monto"].sum()

    local = df[df["Compra_Local"].notna()]
    monto_local = local["Total"].where(local["Compra_Local"] == 1, 0)
    resumen["Porcentaje_Compra_Local"] = (
        monto_local.groupby(local["Region"], observed=True).sum()
        / local.groupby("Region", observed=True)["Total"].sum()
    )

    desde_lima = df["Region_Proveedor"].isin(MACRORREGIONES["LIMA Y CALLAO"])
    resumen["Porcentaje_Proveedor_Lima"] = (
        df["Total"].where(desde_lima, 0).groupby(df["Region"], observed=True).sum() / resumen["Monto"]
    )
    return resumen.sort_values("Monto", ascending=False).round(4).reset_index()


def ejecutar_metricas(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Calcula las métricas de mercado y territoriales.

    Args:
        df: Órdenes enriquecidas con el padrón.

    Returns:
        El dataset con la ubicación de cada compra, el resumen por catálogo,
        la concentración por catálogo y año, y el resumen por departamento.

    Raises:
        ErrorValidacionDatos: Si faltan columnas de entrada.
    """
    print("\nMÉTRICAS: concentración de mercado y compra local")
    validar_columnas(df, COLUMNAS_ENTRADA, "Métricas")

    df = ubicar_compras(df)
    resumen_catalogos = resumir_catalogos(df)
    concentracion_anual = calcular_concentracion(df, ["Catalogo", "Anio"])
    resumen_regional = resumir_regiones(df)

    monto_alto = resumen_catalogos.loc[resumen_catalogos["Nivel_Concentracion"] == "ALTO", "Monto"].sum()
    print(
        f"   Catálogos con concentración alta (HHI >= {UMBRAL_HHI_ALTO}): "
        f"{(resumen_catalogos['Nivel_Concentracion'] == 'ALTO').sum()} de {len(resumen_catalogos)}, "
        f"con el {monto_alto / resumen_catalogos['Monto'].sum():.1%} del monto"
    )
    alto_regional = resumen_catalogos["Nivel_Concentracion_Regional"] == "ALTO"
    print(
        f"   Medido dentro de cada departamento (HHI regional): {alto_regional.sum()} catálogos con concentración alta, "
        f"con el {resumen_catalogos.loc[alto_regional, 'Monto'].sum() / resumen_catalogos['Monto'].sum():.1%} del monto"
    )
    fuera_lima = df.loc[df["Ambito"] == AMBITO_REGIONES, "Total"].sum() / df.loc[df["Ambito"] != REGION_NO_DETERMINADA, "Total"].sum()
    print(f"   Monto comprado por entidades fuera de Lima Metropolitana y Callao: {fuera_lima:.1%}")
    return df, resumen_catalogos, concentracion_anual, resumen_regional
