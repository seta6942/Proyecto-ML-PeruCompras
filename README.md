# Detección de anomalías y pronóstico de demanda en compras del Estado

Analizo las órdenes de compra de los Catálogos Electrónicos de Perú Compras, el canal por el que las entidades del Estado peruano compran bienes estándar (computadoras, útiles, llantas, mobiliario) a proveedores precalificados.

Construí un pipeline que descarga los archivos mensuales de la Plataforma Nacional de Datos Abiertos, los une, los limpia y cruza a cada proveedor y entidad con el padrón RUC de SUNAT. Con esos datos mido cuánto se concentra cada mercado y cuánto se compra dentro del mismo departamento, marco las entidades que dependen de un solo proveedor y las órdenes atípicas, y pronostico la demanda de los seis meses siguientes. Los resultados se exploran en un dashboard de Power BI.

## Resultados

Órdenes de enero de 2022 a noviembre de 2026 y padrón RUC de noviembre de 2026.

| Indicador | Valor |
| :--- | ---: |
| Órdenes de compra únicas | 523 660 |
| Monto comprado (con IGV) | S/ 8 847 millones |
| Entidades compradoras | 2 356 |
| Proveedores | 3 569 |
| Monto comprado a proveedores del mismo departamento | 50.4% |
| Monto comprado por entidades fuera de Lima Metropolitana y Callao | 53.2% |
| Pares entidad-catálogo con un proveedor que concentra el 80% o más | 131 de 7 325 (1.8%) |
| Monto a proveedores con alerta en el padrón | 3.5% |
| Órdenes atípicas (Isolation Forest) | 5 237 (1.0%), con el 32.3% del monto |
| Error del pronóstico mensual (WAPE) de XGBoost y de la mejor regla simple | 25.0% y 32.9% |

Con el HHI medido dentro de cada departamento, el 98.0% del monto se compra en catálogos sin concentración. Los nueve catálogos con concentración alta tienen menos de 20 proveedores cada uno y entre todos suman el 0.1% del monto. La mitad del gasto se queda en el departamento de la entidad, y aun así los proveedores de Lima y Callao se llevan el 63.8% del monto. Ese porcentaje y el de compra local dejan fuera el monto cuyo departamento no se conoce, cerca del 3%, casi todo de proveedores que no figuran en el padrón.

| Catálogo | Órdenes | Monto (S/ millones) | Proveedores | HHI nacional | HHI por departamento |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Computadoras y escáneres | 40 791 | 3 310.8 | 690 | 0.024 | 0.063 |
| Impresoras y consumibles | 149 258 | 1 514.7 | 1 058 | 0.008 | 0.021 |
| Útiles de escritorio | 143 072 | 1 055.8 | 905 | 0.017 | 0.046 |
| Tuberías, pinturas y sanitarios | 26 976 | 870.8 | 639 | 0.018 | 0.060 |
| Limpieza y aseo | 57 205 | 428.0 | 707 | 0.016 | 0.030 |
| Herramientas y bienes diversos | 21 296 | 385.7 | 492 | 0.011 | 0.054 |
| Llantas y neumáticos | 24 784 | 296.6 | 233 | 0.021 | 0.072 |
| Mobiliario | 18 540 | 204.7 | 356 | 0.015 | 0.027 |

Estos ocho catálogos suman el 91.2% del monto. Computadoras y escáneres tiene el 37.4% del gasto con apenas el 7.8% de las órdenes.

## Estructura del repositorio

```text
Proyecto ML PeruCompras/
├── Data/                          Archivos descargados (no se versionan)
│   ├── ordenes_compra/            59 archivos mensuales ReportePCBienesAAAAMM.csv
│   ├── padron_ruc/                Padrón RUC de SUNAT en ZIP
│   └── procesado/                 Parquet intermedios y padrón filtrado
├── Outputs/                       Salidas que genera el pipeline
│   └── powerbi/                   Tablas del modelo estrella para el dashboard
├── dashboard/                     Proyecto de Power BI (PBIP)
│   ├── Dashboard_PeruCompras.pbip
│   ├── Dashboard_PeruCompras.SemanticModel/   Modelo en TMDL: tablas, relaciones y medidas DAX
│   └── Dashboard_PeruCompras.Report/          Reporte en PBIR: páginas, visuales y tema
├── docs/
│   ├── dashboard_powerbi.md       Modelo de datos, medidas DAX y páginas del dashboard
│   └── capturas/                  Capturas de las siete páginas del dashboard
├── src/
│   ├── configuracion.py           Rutas, fuentes, mapeos y parámetros de todas las fases
│   ├── descarga.py                Fase 0: descarga incremental desde el portal de datos abiertos
│   ├── extraccion.py              Fase 1a: lectura de los archivos mensuales y registro de lectura
│   ├── transformacion.py          Fase 1b: textos, fechas, montos, catálogos, RUC y deduplicación
│   ├── limpieza.py                Funciones vectorizadas de limpieza de textos, montos, fechas y RUC
│   ├── validacion.py              Validaciones de esquema, llaves e integridad referencial
│   ├── padron.py                  Cruce con el padrón RUC de SUNAT
│   ├── metricas.py                Concentración de mercado (HHI, CR4) y compra local
│   ├── dependencia.py             Fase 2: dependencia entre entidades y proveedores
│   ├── anomalias.py               Fase 3: Isolation Forest
│   ├── pronostico.py              Fase 4: XGBoost global y reglas de referencia
│   ├── powerbi.py                 Fase 5: tablas del modelo estrella
│   ├── graficos.py                Estilo común de los gráficos
│   └── almacenamiento.py          Escritura de tablas, Parquet y figuras
├── PERUCOMPRAS_ML_Pipeline.py     Orquesta las fases y guarda sus salidas
└── requirements.txt
```

Separé el código en módulos que siguen las etapas del pipeline: extracción, transformación, validación, modelado y almacenamiento. Cada fase recibe un DataFrame, revisa al inicio que tenga las columnas que necesita y devuelve sus resultados sin escribir en disco. Solo el orquestador guarda archivos y decide dónde va cada salida, así puedo probar cada fase por separado y todas las tablas salen con la misma codificación.

## Ejecución

Requiere Python 3.10 o superior.

```bash
pip install -r requirements.txt
python PERUCOMPRAS_ML_Pipeline.py
```

La primera ejecución descarga unos 520 MB: 268 MB de órdenes y 255 MB del padrón RUC comprimido. Después, cada ejecución consulta la API del portal y baja solo los archivos nuevos o los que cambiaron de tamaño. Para trabajar con lo que ya está en disco:

```bash
python PERUCOMPRAS_ML_Pipeline.py --sin-descarga
```

Las rutas se resuelven desde la raíz del repositorio, así que el script se puede lanzar desde cualquier carpeta. Todos los modelos usan la semilla `SEMILLA = 42`, por lo que dos ejecuciones con los mismos datos dan salidas idénticas. Sin descarga, el pipeline completo tarda poco más de un minuto. La primera lectura del padrón toma más, porque recorre más de 20 millones de contribuyentes.

Si falla una descarga o la lectura de un archivo, el error queda en `registro_descargas.csv` o `registro_lectura.csv` y el proceso sigue con los demás meses. Si falta una columna obligatoria o hay una llave repetida, el pipeline se detiene con un mensaje que indica la etapa afectada.

| Salida | Contenido |
| :--- | :--- |
| `registro_descargas.csv` | Estado de cada archivo del portal: descargado, sin cambios o con error |
| `registro_lectura.csv` | Codificación, filas leídas y esperadas y columnas sin mapeo de cada archivo |
| `reporte_calidad_datos.csv` | Cada chequeo del ETL, las filas afectadas y el tratamiento |
| `resumen_catalogos.csv` | Órdenes, monto, proveedores, HHI, CR4 y compra local por catálogo |
| `concentracion_anual.csv` | HHI y CR4 de cada catálogo por año |
| `resumen_regional.csv` | Monto, entidades y compra local por departamento |
| `dependencia_entidad_catalogo.csv` | Proveedor principal y su participación en cada par entidad-catálogo |
| `resumen_anomalias.csv` | Órdenes y monto atípicos por motivo |
| `anomalias_por_motivo.png` | Órdenes atípicas por motivo |
| `pronostico_demanda.csv` | Monto real y pronosticado por catálogo y mes, con intervalo |
| `pronostico_total.csv` | Lo mismo para el total mensual |
| `metricas_pronostico.csv` | WAPE y MAE de XGBoost y de las tres reglas simples |
| `pronostico_total.png` | Monto mensual real y pronosticado |
| `powerbi/` | `Ordenes.parquet` y las tablas de dimensiones y resultados del dashboard |

`Data/procesado/` guarda además `ordenes_consolidadas.parquet` (resultado del ETL) y `ordenes_enriquecidas.parquet` (con padrón, métricas, dependencia y anomalías). No los versiono porque contienen los RUC y nombres de personas naturales.

## Fases del pipeline

### Fase 0: descarga incremental

El portal usa DKAN, que es compatible con la API de acción de CKAN. Con `package_show` obtengo los recursos de cada dataset, y un patrón reconoce los archivos mensuales por su nombre (`ReportePCBienes202611.csv`, `PadronRUC_202611.zip`). Un archivo se vuelve a bajar solo si falta en disco o si cambió su tamaño. La descarga va por bloques de 1 MiB, con tres intentos por archivo y un segundo de pausa entre uno y otro para no saturar el portal. Del padrón bajo solo el corte más reciente.

### Fase 1: ETL multi-archivo

Los 59 archivos suman 523 660 filas, una por orden. En todos, el número de registros que cuento aparte coincide con las filas que lee pandas. El estado de cada orden es el que tenía el día en que se generó su archivo mensual: si se anuló después, los datos no lo muestran.

| Problema detectado | Tratamiento |
| :--- | :--- |
| 58 archivos en Windows-1252 y uno en UTF-8 con BOM | Se prueba primero `utf-8-sig`, después `cp1252` y al final `latin-1`. Latin-1 acepta cualquier byte: si fuera primero, leería el archivo UTF-8 sin error y con las tildes rotas |
| 10 132 celdas de `Estado_Orden` que empiezan con una tabulación | Se quitan tabulaciones y espacios sobrantes en todas las columnas de texto |
| El archivo de junio de 2024 trae las fechas como `D/MM/AAAA HH:MM` (7 880 filas); los demás usan ISO | `convertir_fechas` prueba cada formato de forma vectorizada, empezando por ISO, y solo sobre los valores que el anterior no reconoció |
| `URL_Documento_Estado` vacía en el 99.4% de las filas y `Cesion_Derechos` en el 100% | Se descartan las columnas con más del 90% de nulos |
| El acuerdo marco llega en 71 variantes de texto que mezclan el código de la edición y el catálogo | `separar_acuerdo_marco` separa el código (46 ediciones) del catálogo (30 catálogos) |
| 905 RUC de entidades y 23 de proveedores con más de un nombre (abreviaturas, cambios de razón social) | Se usa el nombre de la orden más reciente |
| 865 proveedores que no son persona jurídica | Su nombre y su RUC se reemplazan por un seudónimo (`PERSONA NATURAL 015`) en todas las salidas publicables |
| 839 MB en memoria con las columnas de texto como `object` | Las columnas repetitivas pasan a `category` y el DataFrame baja a 261 MB |

Dejé en `reporte_calidad_datos.csv` también los chequeos que no encontraron problemas (montos con formato no estándar, `Sub_Total + IGV` distinto de `Total`, dígito verificador del RUC, órdenes repetidas entre archivos), con cero filas, para que el reporte siga sirviendo cuando se publiquen meses nuevos.

### Padrón RUC

El padrón tiene más de 20 millones de contribuyentes y pesa 3.5 GB sin comprimir. Lo leo desde el ZIP, por trozos y solo con las columnas que uso, y guardo únicamente los RUC que aparecen en las órdenes. De cada RUC tomo la ubicación, que da el departamento de la entidad y del proveedor, además del estado, la condición, el tipo de contribuyente, la actividad económica y el rango de trabajadores. El resultado queda en Parquet, y las ejecuciones siguientes lo leen en milisegundos.

Hay 438 proveedores que no figuran en el padrón de noviembre de 2026, quizá porque se dieron de baja después de vender. Si les sumo los que aparecen como no habidos, no hallados o con baja provisional, son 505 proveedores con alerta y el 3.5% del monto. Como el padrón es de una sola fecha, un proveedor con alerta pudo estar activo cuando vendió, así que la alerta solo marca a quién conviene revisar.

### Métricas de mercado y territorio

El HHI suma los cuadrados de la participación de cada proveedor en el monto de un catálogo. Lo calculo para todo el país y dentro de cada departamento, y el de departamento lo promedio según el monto de cada uno. Medirlo solo a nivel nacional subestima la concentración, porque una entidad de Puno compra a los proveedores que atienden su departamento, que son menos que los del país. Tomé los umbrales de las guías de fusiones horizontales de 2010 del DOJ y la FTC, pasados a la escala de 0 a 1: por debajo de 0.15 no hay concentración, entre 0.15 y 0.25 es moderada y desde 0.25 es alta. El CR4 es la parte del monto que se llevan los cuatro proveedores más grandes del catálogo.

Una orden es de compra local cuando la entidad y el proveedor están en el mismo departamento. El del proveedor sale de su domicilio fiscal, y su almacén puede estar en otro lugar. Cuento Lima y Callao como un solo territorio, porque forman una misma área metropolitana y, separados, casi ninguna compra del Callao sería local. Para el ámbito, la provincia de Lima y el Callao forman Lima Metropolitana, y el resto del país cuenta como regiones, incluidas las demás provincias del departamento de Lima.

### Fase 2: dependencia entre entidades y proveedores

Para cada par entidad-catálogo calculo qué parte del monto se lleva su proveedor principal, que `idxmax` encuentra en una sola pasada. Solo evalúo los pares con al menos 10 órdenes, porque con dos órdenes cualquier proveedor tendría el 50% o el 100%.

De los 7 325 pares evaluables, 131 (1.8%) tienen un proveedor con el 80% o más del monto. Esos pares suman S/ 206.4 millones, el 2.5% del monto evaluable. Computadoras y escáneres explica el 78.3% de ese monto con apenas 24 pares, y casi la mitad de los 131 (64) son de gobiernos regionales y locales. Detrás puede haber poca competencia en la zona o una preferencia que la entidad tendría que justificar. Estos pares sirven para decidir qué revisar primero, y ninguno prueba por sí solo una irregularidad.

### Fase 3: órdenes atípicas

Entrené Isolation Forest con 300 árboles y un 1% de contaminación: con más de 500 mil órdenes quedan unas 5 000 atípicas, una cantidad que un equipo de control puede priorizar por puntaje. El modelo evalúa cinco variables por orden:

| Variable | Qué mide |
| :--- | :--- |
| `Log_Total` | Monto de la orden en logaritmo |
| `Desviacion_Mediana_Catalogo` | Distancia en logaritmo a la mediana de su catálogo en el año (o de todo el periodo si el catálogo tiene menos de 30 órdenes ese año) |
| `Ordenes_Mismo_Dia` | Órdenes que emitió la misma entidad al mismo proveedor en el mismo catálogo ese día |
| `Log_Monto_Mismo_Dia` | Monto que suman esas órdenes |
| `Participacion_Modelo` | Parte del gasto de la entidad en el catálogo que se lleva el proveedor; en los pares con menos de 10 órdenes se usa la mediana, porque su participación no es estable |

Las dos variables del mismo día buscan el fraccionamiento, que es partir una compra en varias órdenes pequeñas al mismo proveedor el mismo día. A cada orden atípica le asigno como motivo la variable en la que más se aleja del resto, según su percentil. Usé percentiles porque las variables tienen distribuciones muy distintas (un conteo que casi siempre vale 1, un logaritmo de montos, una proporción) y un z-score no las haría comparables.

| Motivo | Órdenes |
| :--- | ---: |
| Muchas órdenes el mismo día | 1 516 |
| Monto muy alto | 950 |
| Monto alto para su catálogo | 714 |
| Proveedor dominante en la entidad | 611 |
| Monto diario alto con un proveedor | 539 |
| Monto diario bajo con un proveedor | 401 |
| Monto muy bajo | 270 |
| Monto bajo para su catálogo | 236 |

Las 5 237 órdenes atípicas son el 1.0% de las órdenes y el 32.3% del monto. Pesan tanto en el monto porque las 950 de monto muy alto suman S/ 1 901 millones. El motivo más frecuente, muchas órdenes el mismo día, suma apenas S/ 20 millones.

Como los datos abiertos no traen casos confirmados, no puedo medir la precisión ni la exhaustividad del modelo, y el puntaje solo sirve para ordenar qué revisar.

### Fase 4: pronóstico de la demanda

El pronóstico cubre el monto mensual de los 13 catálogos con al menos 36 meses de historia y compras en el último año. Los demás los sumo en `OTROS CATALOGOS` para que el total pronosticado cuadre con el real. Entrené un solo modelo XGBoost con las 14 series a la vez, porque con 59 meses por serie sería difícil estimar la estacionalidad de cada catálogo por separado. Sus variables son los rezagos de 1, 2, 3 y 12 meses, las medias móviles de 3 y 6 meses, el mes del año, una tendencia y el catálogo. Predice el logaritmo del monto con pérdida de error absoluto. Usé 300 árboles de profundidad 3: cada serie aporta una sola fila por mes, y con árboles más profundos el modelo memorizaría la serie.

Lo evalué con origen móvil en los últimos 12 meses. Para cada mes entreno el modelo con los meses anteriores y pronostico ese mes, y comparo el resultado con tres reglas simples.

| Modelo | WAPE del total mensual | WAPE por catálogo |
| :--- | ---: | ---: |
| XGBoost global | 25.0% | 39.2% |
| Mismo mes del año anterior | 32.9% | 45.9% |
| Mes anterior | 40.5% | 49.7% |
| Media de los últimos 3 meses | 46.3% | 58.4% |

El WAPE divide la suma de los errores absolutos entre la suma del monto real. Lo elegí porque se mantiene estable en enero, cuando el monto se acerca a cero y el MAPE se dispara. De las tres reglas, la estacional es la que más se acerca: en enero casi no hay órdenes porque el presupuesto recién se habilita, y el gasto sube al final del año. XGBoost tiene menos error que ella en el total y por catálogo.

Los seis meses siguientes los pronostico de forma recursiva. El intervalo sale de los cuantiles 10% y 90% del error a un mes en la evaluación, así que en los meses más lejanos se queda corto. Al total le calculo su propio intervalo, porque la suma de los intervalos de cada catálogo quedaría demasiado ancha. Para diciembre de 2026 el pronóstico es de S/ 151.0 millones, con un rango de S/ 101.7 a S/ 225.8 millones.

### Fase 5: dashboard de Power BI

El pipeline exporta un modelo estrella a `Outputs/powerbi/`. La tabla de hechos va en Parquet (523 660 órdenes, 20 MB; en CSV ocuparía 115 MB) y las dimensiones y resultados en CSV. El dashboard está en `dashboard/` como proyecto de Power BI (PBIP). Elegí ese formato porque guarda el modelo (TMDL) y el reporte (PBIR) como texto, así Git muestra qué medida o visual cambió en cada commit.

Son siete páginas: resumen, concentración, territorio, dependencia, atípicos, pronóstico y calidad de datos. El menú lateral tiene la navegación y los filtros de año, catálogo, departamento y tipo de entidad, que se mantienen al pasar de una página a otra. Las tarjetas de cifras, el mapa de compra local y dos gráficos del pronóstico son medidas DAX que dibujan un SVG, y cambian con los filtros como cualquier visual. El mapa es una cuadrícula de departamentos y funciona sin iniciar sesión en Power BI. En la tabla de órdenes atípicas, las órdenes a personas jurídicas enlazan a su PDF público en Perú Compras.

![Página de resumen del dashboard](docs/capturas/01_resumen.png)

![Página de territorio con el mapa de compra local](docs/capturas/03_territorio.png)

![Página de pronóstico](docs/capturas/06_pronostico.png)

Para abrirlo basta con cargar `dashboard/Dashboard_PeruCompras.pbip` en Power BI Desktop y pulsar Actualizar. Las tablas de `Outputs/powerbi/` ya están en el repositorio, así que no hace falta correr el pipeline antes. Si el proyecto está en otra carpeta, hay que cambiar el parámetro `RutaSalidas` en Transformar datos > Editar parámetros. [docs/dashboard_powerbi.md](docs/dashboard_powerbi.md) explica el modelo, las medidas DAX, cada página y los valores de control.

## Criterios técnicos y metodología

### Homologación de esquemas

Los archivos mensuales tienen el mismo diseño, aunque el nombre de una columna puede cambiar de una publicación a otra (schema drift). `MAPEO_COLUMNAS` lleva cada variante al nombre que usa el pipeline; por ejemplo, `DOCUMENTO_ESTADO` y `DOCUMENTO_ESTADO_OCAM` pasan a `URL_Documento_Estado`. Antes de mapear, paso las cabeceras a mayúsculas y les quito tildes y espacios. Si una columna no está en el mapeo, aparece en `registro_lectura.csv`. Hoy todas las columnas de los 59 archivos tienen mapeo.

Leo todas las columnas como texto y después las convierto una por una. Así pandas no adivina un tipo distinto cada mes ni lee los RUC como números.

### Privacidad

El padrón y las órdenes son públicos, y en ellos un proveedor persona natural aparece con su nombre y su RUC, que contiene su DNI. Antes de escribir cualquier salida publicable, a cada proveedor que no es persona jurídica le asigno un identificador `PN-` y un rótulo `PERSONA NATURAL nnn`, numerados por la fecha de su primera orden. Por dentro, las métricas siguen usando el RUC real, así que los resultados no cambian. Los Parquet de `Data/procesado/` conservan el RUC y por eso no los versiono. El código de cada orden también es público, y su PDF en Perú Compras muestra el nombre del proveedor. Por eso el dashboard enlaza solo los PDF de órdenes a personas jurídicas, aunque la tabla muestra el código de todas y con él se puede buscar cualquier orden.
