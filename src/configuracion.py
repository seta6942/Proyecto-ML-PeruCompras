"""
Configuración global del pipeline.

Centraliza rutas, diccionarios de mapeo y parámetros de cada fase para que los
módulos no repitan valores escritos a mano.
"""

from pathlib import Path

# Rutas y parámetros generales

# Las rutas se resuelven desde la raíz del repositorio, así el pipeline funciona
# aunque se lance desde otro directorio.
DIR_RAIZ      = Path(__file__).resolve().parent.parent
DIR_DATOS     = DIR_RAIZ / "Data"
DIR_SALIDAS   = DIR_RAIZ / "Outputs"
DIR_PROCESADO = DIR_DATOS / "procesado"

# Dataset con todas las columnas que agregan las fases del pipeline. Se guarda
# en Parquet: con más de 500 mil órdenes, un CSV ocupa unas seis veces más y
# pierde los tipos de cada columna.
PARQUET_ENRIQUECIDO = DIR_PROCESADO / "ordenes_enriquecidas.parquet"

SEMILLA = 42

# Fase 0: descarga desde la Plataforma Nacional de Datos Abiertos

CSV_REGISTRO_DESCARGAS = DIR_SALIDAS / "registro_descargas.csv"

API_PORTAL = "https://www.datosabiertos.gob.pe/api/3/action"
USER_AGENT = "pipeline-compras-publicas/1.0 (proyecto academico)"

# Cada dataset se identifica por su UUID en el portal. El patrón reconoce los
# cortes mensuales por el nombre del archivo y captura su periodo AAAAMM; los
# demás recursos (diccionario de datos) se ignoran. El portal agrega "_0" al
# nombre cuando un archivo se vuelve a subir, por eso el sufijo es opcional.
DATASETS_PORTAL = {
    "ordenes_compra": {
        "id"     : "30932ab9-2ee8-44d6-98c3-64628397ebc9",
        "carpeta": "ordenes_compra",
        "patron" : r"ReportePCBienes(\d{6})(?:_\d+)?\.csv$",
    },
    # El padrón completo tiene más de 20 millones de contribuyentes y se
    # publica cada mes. Para enriquecer a proveedores y entidades basta el
    # corte más reciente: el estado y la condición del RUC se miden a esa fecha.
    "padron_ruc": {
        "id"        : "6fa1cc86-6e08-4414-8bb0-08091e43e894",
        "carpeta"   : "padron_ruc",
        "patron"    : r"PadronRUC_(\d{6})\.zip$",
        "max_cortes": 1,
    },
}

TIEMPO_ESPERA_API       = 120          # segundos por petición
INTENTOS_DESCARGA       = 3
PAUSA_ENTRE_DESCARGAS   = 1.0          # segundos, para no saturar el portal
TAMANIO_BLOQUE_DESCARGA = 1024 * 1024  # 1 MiB

# Fase 1: ETL multi-archivo

DIR_ORDENES = DIR_DATOS / DATASETS_PORTAL["ordenes_compra"]["carpeta"]
DIR_PADRON  = DIR_DATOS / DATASETS_PORTAL["padron_ruc"]["carpeta"]

PARQUET_CONSOLIDADO  = DIR_PROCESADO / "ordenes_consolidadas.parquet"
CSV_REGISTRO_LECTURA = DIR_SALIDAS / "registro_lectura.csv"
CSV_CALIDAD_DATOS    = DIR_SALIDAS / "reporte_calidad_datos.csv"

# Los archivos de 2022 a 2026 se publican en Latin-1 y alguno en UTF-8.
# utf-8-sig va primero porque un archivo Latin-1 con tildes falla al decodificar
# como UTF-8 y se reintenta; al revés, Latin-1 nunca falla y leería un archivo
# UTF-8 con las tildes rotas ("Ã“" en lugar de "Ó").
ENCODINGS = ["utf-8-sig", "cp1252", "latin-1"]
SEPARADORES_POSIBLES = [";", ",", "|"]

# Las cabeceras traen tildes ("ORDEN_ELECTRÓNICA") que según la codificación
# llegan distintas. Antes de mapear se quitan las tildes, así cada variante
# apunta al mismo nombre canónico. DOCUMENTO_ESTADO es el nombre que usa el
# diccionario oficial; los archivos lo publican como DOCUMENTO_ESTADO_OCAM.
MAPEO_COLUMNAS = {
    "FECHA_PROCESO"               : "Fecha_Proceso",
    "RUC_PROVEEDOR"               : "RUC_Proveedor",
    "PROVEEDOR"                   : "Proveedor",
    "RUC_ENTIDAD"                 : "RUC_Entidad",
    "ENTIDAD"                     : "Entidad",
    "TIPO_PROCEDIMIENTO"          : "Tipo_Procedimiento",
    "ORDEN_ELECTRONICA"           : "Orden",
    "ORDEN_ELECTRONICA_GENERADA"  : "URL_Orden",
    "ESTADO_ORDEN_ELECTRONICA"    : "Estado_Orden",
    "DOCUMENTO_ESTADO"            : "URL_Documento_Estado",
    "DOCUMENTO_ESTADO_OCAM"       : "URL_Documento_Estado",
    "FECHA_FORMALIZACION"         : "Fecha_Formalizacion",
    "FECHA_ULTIMO_ESTADO"         : "Fecha_Ultimo_Estado",
    "SUB_TOTAL"                   : "Sub_Total",
    "IGV"                         : "IGV",
    "TOTAL"                       : "Total",
    "ORDEN_DIGITALIZADA"          : "URL_Orden_Digitalizada",
    "DESCRIPCION_ESTADO"          : "Descripcion_Estado",
    "DESCRIPCION_CESION_DERECHOS" : "Cesion_Derechos",
    "ACUERDO_MARCO"               : "Acuerdo_Marco",
}

# Cada orden electrónica aparece una sola vez: el archivo de un mes trae las
# órdenes formalizadas en ese mes, con el estado que tenían al generarse.
LLAVE_ORDEN = "Orden"

COLS_REQUERIDAS = [
    "Orden", "Fecha_Proceso", "Fecha_Formalizacion", "RUC_Proveedor", "Proveedor",
    "RUC_Entidad", "Entidad", "Tipo_Procedimiento", "Estado_Orden",
    "Sub_Total", "IGV", "Total", "Acuerdo_Marco",
]
COLS_MONTOS = ["Sub_Total", "IGV", "Total"]
COLS_FECHAS = ["Fecha_Proceso", "Fecha_Formalizacion", "Fecha_Ultimo_Estado"]
COLS_TEXTO_NORMALIZADO = [
    "Proveedor", "Entidad", "Tipo_Procedimiento", "Estado_Orden", "Acuerdo_Marco",
]

# Proporción de nulos a partir de la cual una columna se descarta
UMBRAL_NULOS = 0.90

# Columnas de texto con pocos valores distintos que se repiten en cientos de
# miles de filas. Como categoría, pandas guarda cada texto una sola vez y un
# código entero por fila. Los RUC quedan como texto porque son las llaves de
# los cruces con el padrón y las dimensiones.
COLS_CATEGORICAS = [
    "Proveedor", "Entidad", "Tipo_Procedimiento", "Estado_Orden", "Descripcion_Estado",
    "Periodo_Archivo", "Archivo", "Periodo", "Codigo_Acuerdo", "Catalogo", "Catalogo_Nombre",
    "Tipo_Persona", "Proveedor_ID", "Proveedor_Rotulo",
]
COLS_CATEGORICAS_PADRON = [
    "Estado_RUC", "Condicion_RUC", "Tipo_Contribuyente_Proveedor", "Actividad_Economica_Proveedor",
    "Departamento_Proveedor", "Provincia_Proveedor", "Distrito_Proveedor", "Tipo_Entidad",
    "Departamento_Entidad", "Provincia_Entidad", "Distrito_Entidad", "Rango_Trabajadores",
    "Alerta_Proveedor",
]

# Diferencia máxima, en soles, entre Sub_Total + IGV y Total. Los montos se
# publican con dos decimales y el redondeo puede dejar un céntimo de diferencia.
TOLERANCIA_TOTAL = 0.05

# El acuerdo marco se publica como "EXT-CE-2021-7 ÚTILES DE ESCRITORIO..." o
# solo con el nombre. El código identifica la edición del acuerdo (cambia cada
# vez que Perú Compras lo vuelve a convocar) y el nombre identifica el catálogo
# de bienes, que se mantiene entre ediciones. Las series de tiempo y la
# concentración se miden por catálogo para que una nueva edición no corte la
# historia.
PATRON_ACUERDO_MARCO = r"^(?P<codigo>[A-Z]{2,4}-CE-\d{4}-\d+)\s+(?P<catalogo>.+)$"
SIN_CODIGO = "SIN CODIGO"

# Los dos primeros dígitos del RUC indican el tipo de contribuyente: 10, 15 y
# 17 corresponden a personas naturales y 20 a personas jurídicas.
TIPO_PERSONA_POR_PREFIJO = {
    "10": "PERSONA NATURAL",
    "15": "PERSONA NATURAL",
    "17": "PERSONA NATURAL",
    "20": "PERSONA JURIDICA",
}
TIPO_PERSONA_OTRO = "OTRO"
TIPO_PERSONA_JURIDICA = "PERSONA JURIDICA"

# Los proveedores que no son persona jurídica aparecen en las salidas con un
# seudónimo: su nombre es el de una persona y su RUC contiene su DNI. Los
# datos abiertos los publican, pero el dashboard y las tablas del repositorio
# no necesitan identificarlos para el análisis.
PREFIJO_ID_PERSONA_NATURAL = "PN-"
ROTULO_PERSONA_NATURAL     = "PERSONA NATURAL"

# Pesos del dígito verificador del RUC (módulo 11) para los 10 primeros dígitos
PESOS_DIGITO_RUC = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]

# Enriquecimiento con el padrón RUC de SUNAT

PARQUET_PADRON = DIR_PROCESADO / "padron_filtrado.parquet"

# Se leen solo las columnas que se usan y en trozos de dos millones de filas:
# el CSV del padrón ocupa 3.5 GB sin comprimir y no cabe entero en memoria.
COLUMNAS_PADRON = {
    "RUC"                                        : "RUC",
    "Estado"                                     : "Estado_RUC",
    "Condicion"                                  : "Condicion_RUC",
    "Tipo"                                       : "Tipo_Contribuyente",
    "Actividad_Economica_CIIU_revision4_Principal": "Actividad_Economica",
    "NroTrab"                                    : "Trabajadores",
    "Departamento"                               : "Departamento",
    "Provincia"                                  : "Provincia",
    "Distrito"                                   : "Distrito",
}
TAMANIO_TROZO_PADRON = 2_000_000

# El padrón publicado solo incluye contribuyentes activos o con baja
# provisional. Un RUC que no aparece probablemente tiene baja definitiva.
SIN_PADRON = "NO FIGURA EN EL PADRON"
VALOR_NO_DISPONIBLE = "NO DISPONIBLE"
ESTADO_ACTIVO   = "ACTIVO"
CONDICION_HABIDO = "HABIDO"

# Rangos de trabajadores declarados a SUNAT. Es una aproximación al tamaño
# de la empresa: la ley MYPE la define por ventas, que el padrón no publica.
RANGOS_TRABAJADORES = {
    "1 A 10"     : (0, 10),
    "11 A 50"    : (11, 50),
    "51 A 250"   : (51, 250),
    "MAS DE 250" : (251, float("inf")),
}
TRABAJADORES_SIN_DATO = "SIN DATO"

# Métricas de mercado y territoriales

CSV_RESUMEN_CATALOGOS   = DIR_SALIDAS / "resumen_catalogos.csv"
CSV_CONCENTRACION_ANUAL = DIR_SALIDAS / "concentracion_anual.csv"
CSV_RESUMEN_REGIONAL    = DIR_SALIDAS / "resumen_regional.csv"

REGION_NO_DETERMINADA = "NO DETERMINADO"
AMBITO_LIMA     = "LIMA METROPOLITANA Y CALLAO"
AMBITO_REGIONES = "REGIONES"

# Agrupación geográfica convencional de los departamentos del Perú. Lima y
# Callao forman su propio grupo porque concentran la mayoría de proveedores y
# ocultarían la distribución en el resto del país.
MACRORREGIONES = {
    "LIMA Y CALLAO": ["LIMA", "CALLAO"],
    "NORTE"        : ["TUMBES", "PIURA", "LAMBAYEQUE", "LA LIBERTAD", "CAJAMARCA", "ANCASH"],
    "CENTRO"       : ["HUANUCO", "PASCO", "JUNIN", "HUANCAVELICA", "ICA", "AYACUCHO"],
    "SUR"          : ["AREQUIPA", "MOQUEGUA", "TACNA", "PUNO", "CUSCO", "APURIMAC", "MADRE DE DIOS"],
    "ORIENTE"      : ["AMAZONAS", "SAN MARTIN", "LORETO", "UCAYALI"],
}

# Umbrales del índice de Herfindahl-Hirschman (HHI, en escala 0 a 1) de las
# guías de concentraciones horizontales del DOJ y la FTC de Estados Unidos
# (2010), que en su escala de 0 a 10 000 usan 1 500 y 2 500.
UMBRAL_HHI_MODERADO = 0.15
UMBRAL_HHI_ALTO     = 0.25
NIVELES_CONCENTRACION = ["NO CONCENTRADO", "MODERADO", "ALTO"]

# Número de proveedores principales para la razón de concentración CR4
N_PROVEEDORES_CR = 4

# Fase 2: dependencia entre entidades y proveedores

CSV_DEPENDENCIA = DIR_SALIDAS / "dependencia_entidad_catalogo.csv"

# Una entidad depende de un proveedor cuando le compra a él la mayor parte de
# lo que compra en un catálogo. Con menos de 10 órdenes la participación es
# poco estable (con 2 órdenes, cualquier proveedor tiene 50% o 100%).
MIN_ORDENES_DEPENDENCIA = 10
UMBRAL_DEPENDENCIA      = 0.80

# Fase 3: órdenes atípicas

CSV_RESUMEN_ANOMALIAS = DIR_SALIDAS / "resumen_anomalias.csv"
PNG_ANOMALIAS         = DIR_SALIDAS / "anomalias_por_motivo.png"

# Con más de 500 mil órdenes, un 1% deja unas 5 000 órdenes atípicas, una
# cantidad que un equipo de control puede priorizar por puntaje.
CONTAMINACION_ANOMALIAS = 0.01
N_ARBOLES_ANOMALIAS     = 300

# Mínimo de órdenes de un catálogo en un año para compararlas con su mediana
MIN_ORDENES_REFERENCIA = 30

# Fase 4: pronóstico de la demanda mensual por catálogo

CSV_PRONOSTICO          = DIR_SALIDAS / "pronostico_demanda.csv"
CSV_PRONOSTICO_TOTAL    = DIR_SALIDAS / "pronostico_total.csv"
CSV_METRICAS_PRONOSTICO = DIR_SALIDAS / "metricas_pronostico.csv"
PNG_PRONOSTICO          = DIR_SALIDAS / "pronostico_total.png"

# Se pronostican los catálogos con historia suficiente para estimar la
# estacionalidad anual (tres ciclos) y con compras en el último año. Los
# demás se suman en un grupo para que el total pronosticado cuadre.
MIN_MESES_HISTORIA = 36
CATALOGO_OTROS     = "OTROS CATALOGOS"

MESES_EVALUACION  = 12     # origen móvil: se reentrena y evalúa mes a mes
HORIZONTE_FUTURO  = 6      # meses a pronosticar después del último dato
REZAGOS           = [1, 2, 3, 12]
VENTANAS_MEDIA    = [3, 6]

# Hiperparámetros conservadores: cada catálogo aporta una fila por mes, así
# que el modelo global entrena con pocas centenas de filas y árboles
# profundos memorizarían la serie.
HIPERPARAMETROS_PRONOSTICO = {
    "objective"       : "reg:absoluteerror",
    "n_estimators"    : 300,
    "learning_rate"   : 0.05,
    "max_depth"       : 3,
    "min_child_weight": 5,
    "subsample"       : 0.8,
    "colsample_bytree": 0.8,
    "tree_method"     : "hist",
}

# Fase 5: modelo estrella para Power BI

DIR_POWERBI = DIR_SALIDAS / "powerbi"

# La tabla de hechos va en Parquet: con medio millón de órdenes, el CSV pesa
# unos 115 MB (el Parquet, 20 MB) y Power BI tendría que convertir cada
# columna al leerlo
PARQUET_HECHOS_PBI = DIR_POWERBI / "Ordenes.parquet"

# Plantilla del enlace público al PDF de cada orden. Power BI guarda solo el
# número de la orden y arma el enlace al mostrarlo; así no carga medio millón
# de textos de 110 caracteres.
PLANTILLA_URL_ORDEN = (
    "https://apps1.perucompras.gob.pe//OrdenCompra/obtenerPdfOrdenPublico?ID_OrdenCompra={id}&ImprimirCompleto=1"
)
PATRON_ID_ORDEN = r"ID_OrdenCompra=(\d+)"

# Nombres cortos para los gráficos: los nombres oficiales llegan a 80
# caracteres y no caben en un eje
CATALOGOS_CORTOS = {
    "COMPUTADORAS DE ESCRITORIO, COMPUTADORAS PORTATILES Y ESCANERES"                  : "Computadoras y escáneres",
    "IMPRESORAS, CONSUMIBLES, REPUESTOS Y ACCESORIOS DE OFICINA"                       : "Impresoras y consumibles",
    "UTILES DE ESCRITORIO, PAPELES Y CARTONES"                                         : "Útiles de escritorio",
    "TUBERIAS, PINTURAS, CERAMICOS, SANITARIOS, ACCESORIOS, Y COMPLEMENTOS EN GENERAL" : "Tuberías, pinturas y sanitarios",
    "MATERIALES E INSUMOS DE LIMPIEZA, PAPELES PARA ASEO Y LIMPIEZA"                   : "Limpieza y aseo",
    "BIENES Y HERRAMIENTAS PARA USOS DIVERSOS"                                         : "Herramientas y bienes diversos",
    "LLANTAS, NEUMATICOS Y ACCESORIOS"                                                 : "Llantas y neumáticos",
    "MOBILIARIO EN GENERAL"                                                            : "Mobiliario",
    "ACCESORIOS DOMESTICOS Y BIENES PARA USOS DIVERSOS"                                : "Accesorios domésticos",
    "PRODUCTOS DE MADERA ASERRADA PARA USO ESTRUCTURAL Y PARA USO EN ENCOFRADOS"       : "Madera aserrada",
    "EQUIPOS MULTIMEDIA Y ACCESORIOS"                                                  : "Equipos multimedia",
    "ALIMENTOS PARA CONSUMO HUMANO"                                                    : "Alimentos",
    "EQUIPOS DE AIRE ACONDICIONADO, SIMILARES Y ACCESORIOS"                            : "Aire acondicionado",
    "BATERIAS, PILAS Y ACCESORIOS"                                                     : "Baterías y pilas",
    "MATERIALES DE PROTECCION PARA LA SALUD"                                           : "Protección para la salud",
    "LUMINARIAS, MATERIALES ELECTRICOS, Y CABLES ELECTRICOS"                           : "Luminarias y material eléctrico",
    "BEBIDAS NO ALCOHOLICAS"                                                           : "Bebidas no alcohólicas",
    "CEREALES, ACEITE, AZUCARES Y MENESTRAS"                                           : "Cereales, aceite y menestras",
    "MAQUINAS, EQUIPOS Y HERRAMIENTAS PARA JARDINERIA, SILVICULTURA Y AGRICULTURA"     : "Jardinería y agricultura",
    "MATERIAL DE PLASTICO, MATERIAL DE VIDRIO Y MATERIAL DE LABORATORIO CLINICO"       : "Material de laboratorio clínico",
    "COMPONENTES PARA SISTEMAS FOTOVOLTAICOS"                                          : "Sistemas fotovoltaicos",
    "CALZADO"                                                                          : "Calzado",
    "CALZADO Y BOTAS"                                                                  : "Calzado y botas",
    "CESPED SINTETICO"                                                                 : "Césped sintético",
    "VESTIMENTA: I) FORMAL, II) DEPORTIVA Y III) DE FAENA"                             : "Vestimenta",
    "MEDIDORES ELECTRONICOS Y CAJAS PORTAMEDIDOR"                                      : "Medidores electrónicos",
    "DISPOSITIVOS Y ACCESORIOS PARA PROTECCION DE CIRCUITOS"                           : "Protección de circuitos",
    "TUBOS HEMATOLOGICOS PARA LABORATORIO"                                             : "Tubos hematológicos",
    "PANALES Y AFINES"                                                                 : "Pañales",
    "DISPOSITIVO MEDICO DE DIAGNOSTICO IN VITRO"                                       : "Diagnóstico in vitro",
    "OTROS CATALOGOS"                                                                  : "Otros catálogos",
}

# Código ISO 3166-2 de cada departamento y su celda en el mapa de cuadrícula
# (fila, columna). La cuadrícula conserva la posición relativa de los
# departamentos y les da a todos el mismo tamaño, así Tumbes o Callao se leen
# igual que Loreto. Misma disposición que el dashboard de ProInnóvate.
CODIGOS_DEPARTAMENTOS = {
    "AMAZONAS": "AMA", "ANCASH": "ANC", "APURIMAC": "APU", "AREQUIPA": "ARE", "AYACUCHO": "AYA",
    "CAJAMARCA": "CAJ", "CALLAO": "CAL", "CUSCO": "CUS", "HUANCAVELICA": "HUV", "HUANUCO": "HUC",
    "ICA": "ICA", "JUNIN": "JUN", "LA LIBERTAD": "LAL", "LAMBAYEQUE": "LAM", "LIMA": "LIM",
    "LORETO": "LOR", "MADRE DE DIOS": "MDD", "MOQUEGUA": "MOQ", "PASCO": "PAS", "PIURA": "PIU",
    "PUNO": "PUN", "SAN MARTIN": "SAM", "TACNA": "TAC", "TUMBES": "TUM", "UCAYALI": "UCA",
}
CELDAS_MAPA = {
    "TUMBES": (0, 0), "AMAZONAS": (0, 2), "LORETO": (0, 3),
    "PIURA": (1, 0), "CAJAMARCA": (1, 1), "SAN MARTIN": (1, 2),
    "LAMBAYEQUE": (2, 0), "LA LIBERTAD": (2, 1), "HUANUCO": (2, 2), "UCAYALI": (2, 3),
    "ANCASH": (3, 1), "PASCO": (3, 2),
    "CALLAO": (4, 0), "LIMA": (4, 1), "JUNIN": (4, 2), "CUSCO": (4, 3), "MADRE DE DIOS": (4, 4),
    "ICA": (5, 1), "HUANCAVELICA": (5, 2), "APURIMAC": (5, 3), "PUNO": (5, 4),
    "AYACUCHO": (6, 2), "AREQUIPA": (6, 3),
    "MOQUEGUA": (7, 3), "TACNA": (7, 4),
}

# Coordenadas aproximadas (latitud, longitud) de la capital de cada
# departamento. Con solo el nombre, Power BI ubica mal algunos departamentos
# ("AMAZONAS" en Brasil, "LA LIBERTAD" en El Salvador).
COORDENADAS_DEPARTAMENTOS = {
    "AMAZONAS"     : (-6.2317, -77.8690),
    "ANCASH"       : (-9.5278, -77.5278),
    "APURIMAC"     : (-13.6339, -72.8814),
    "AREQUIPA"     : (-16.4090, -71.5375),
    "AYACUCHO"     : (-13.1588, -74.2239),
    "CAJAMARCA"    : (-7.1638, -78.5003),
    "CALLAO"       : (-12.0566, -77.1181),
    "CUSCO"        : (-13.5320, -71.9675),
    "HUANCAVELICA" : (-12.7861, -74.9760),
    "HUANUCO"      : (-9.9306, -76.2422),
    "ICA"          : (-14.0678, -75.7286),
    "JUNIN"        : (-12.0651, -75.2049),
    "LA LIBERTAD"  : (-8.1116, -79.0288),
    "LAMBAYEQUE"   : (-6.7714, -79.8409),
    "LIMA"         : (-12.0464, -77.0428),
    "LORETO"       : (-3.7491, -73.2538),
    "MADRE DE DIOS": (-12.5933, -69.1891),
    "MOQUEGUA"     : (-17.1983, -70.9357),
    "PASCO"        : (-10.6864, -76.2625),
    "PIURA"        : (-5.1945, -80.6328),
    "PUNO"         : (-15.8402, -70.0219),
    "SAN MARTIN"   : (-6.0342, -76.9717),
    "TACNA"        : (-18.0146, -70.2536),
    "TUMBES"       : (-3.5669, -80.4515),
    "UCAYALI"      : (-8.3791, -74.5539),
}
