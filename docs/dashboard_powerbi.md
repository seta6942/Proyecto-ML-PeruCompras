# Dashboard de Power BI

El dashboard parte de cuánto compra el Estado en cada catálogo. Las páginas siguientes miden la concentración de cada mercado y la compra local, marcan las entidades que dependen de un proveedor y las órdenes atípicas, y muestran el pronóstico de los próximos meses. Lee las tablas que `PERUCOMPRAS_ML_Pipeline.py` deja en `Outputs/powerbi/`.

## Formato del proyecto

El dashboard está guardado como proyecto de Power BI (PBIP) en `dashboard/`. El PBIP guarda el modelo y el reporte en archivos de texto (un `.pbix` es un solo binario), y por eso Git muestra en cada commit qué medida, relación o visual cambió.

| Carpeta o archivo | Contenido |
| :--- | :--- |
| `Dashboard_PeruCompras.pbip` | Punto de entrada que abre Power BI Desktop |
| `Dashboard_PeruCompras.SemanticModel/definition/` | Modelo en TMDL: una carpeta `tables/` con un archivo por tabla, `relationships.tmdl` y el parámetro `RutaSalidas` en `expressions.tmdl` |
| `Dashboard_PeruCompras.Report/definition/` | Reporte en PBIR: un `page.json` por página y un `visual.json` por visual |
| `Dashboard_PeruCompras.Report/StaticResources/` | Tema `TemaPeruCompras.json` y una imagen de fondo por página (`fondo_<código>.png`) con el menú lateral y las tarjetas |

La caché con los datos (`.pbi/cache.abf`) y la configuración local (`.pbi/localSettings.json`) no se versionan. Por eso, al abrir el proyecto en otro equipo:

1. Se ejecuta el pipeline para generar `Outputs/powerbi/`. El repositorio ya incluye esas tablas, así que este paso solo hace falta si cambian los datos.
2. Se abre `dashboard/Dashboard_PeruCompras.pbip` en Power BI Desktop.
3. Si el repositorio está en otra ruta, se cambia `RutaSalidas` en Transformar datos > Editar parámetros.
4. Se pulsa Inicio > Actualizar.

Para compartir un solo archivo, se usa Archivo > Guardar como con el tipo `.pbix`.

## 1. Modelo de datos

El modelo es un esquema estrella. La tabla de hechos tiene una orden de compra por fila y la filtran cuatro dimensiones. Las tablas de dependencia y de pronóstico comparten esas dimensiones.

| Tabla | Origen | Filas | Llave |
| :--- | :--- | ---: | :--- |
| `Ordenes` | `Outputs/powerbi/Ordenes.parquet` | 523 660 | `Orden` |
| `Dim_Entidad` | `Dim_Entidad.csv` | 2 356 | `RUC_Entidad` |
| `Dim_Proveedor` | `Dim_Proveedor.csv` | 3 569 | `Proveedor_ID` |
| `Dim_Catalogo` | `Dim_Catalogo.csv` | 31 | `Catalogo` |
| `Dim_Region` | `Dim_Region.csv` | 26 | `Region` |
| `Dependencia` | `Dependencia.csv` | 16 161 | `RUC_Entidad` + `Catalogo` |
| `Pronostico` | `Pronostico.csv` | 910 | `Catalogo` + `Fecha` |
| `Pronostico_Total` | `Pronostico_Total.csv` | 65 | `Fecha` |
| `Metricas_Pronostico` | `Metricas_Pronostico.csv` | 8 | `Modelo` + `Nivel` |
| `Calidad_Datos` | `Calidad_Datos.csv` | 23 | `Paso` |
| `Calendario` | Tabla calculada en DAX | 1 977 | `Fecha` |

`Dim_Catalogo` tiene 31 filas: los 30 catálogos y el grupo `OTROS CATALOGOS`, que reúne en el pronóstico a los catálogos con menos de 36 meses de historia o sin compras en el último año. `Dim_Region` tiene los 24 departamentos, el Callao y `NO DETERMINADO` para las 6 entidades sin departamento en el padrón.

La tabla de hechos va en Parquet. Con más de medio millón de filas ocupa 20 MB (en CSV serían 115 MB), conserva el tipo de cada columna y Power Query la lee sin interpretar separadores.

### Relaciones

| Desde (muchos) | Hacia (uno) | Dirección del filtro |
| :--- | :--- | :--- |
| `Ordenes[RUC_Entidad]` | `Dim_Entidad[RUC_Entidad]` | Única |
| `Ordenes[Proveedor_ID]` | `Dim_Proveedor[Proveedor_ID]` | Única |
| `Ordenes[Catalogo]` | `Dim_Catalogo[Catalogo]` | Única |
| `Ordenes[Fecha]` | `Calendario[Fecha]` | Única |
| `Dim_Entidad[Region]` | `Dim_Region[Region]` | Única |
| `Dependencia[RUC_Entidad]` | `Dim_Entidad[RUC_Entidad]` | Única |
| `Dependencia[Catalogo]` | `Dim_Catalogo[Catalogo]` | Única |
| `Pronostico[Catalogo]` | `Dim_Catalogo[Catalogo]` | Única |
| `Pronostico[Fecha]` | `Calendario[Fecha]` | Única |
| `Pronostico_Total[Fecha]` | `Calendario[Fecha]` | Única |

Los filtros van siempre de la dimensión a la tabla de hechos. El departamento de una orden es el de su entidad compradora, por eso `Dim_Region` filtra a `Ordenes` a través de `Dim_Entidad` (un copo de nieve de un nivel) y la tabla de hechos no repite la columna. El departamento del proveedor sí está en `Ordenes[Region_Proveedor]`, porque es la otra mitad de la compra local.

### Carga en Power Query

- Las tablas CSV se leen con `Csv.Document` y codificación `65001` (UTF-8); la tabla de hechos, con `Parquet.Document`. La carpeta sale del parámetro `RutaSalidas`, así que basta cambiar un valor para mover el proyecto.
- Los tipos se asignan con `Table.TransformColumnTypes` y la cultura `"en-US"`, de modo que la carga no depende de la configuración regional del equipo.
- Los RUC, `Proveedor_ID` y los códigos de orden se cargan como texto. Un RUC como número se sumaría en los visuales y se mostraría con separadores de miles.
- Las columnas de llaves e indicadores 0/1 están ocultas y tienen `summarizeBy: none`. Las medidas las usan, pero no aparecen en la lista de campos.
- La detección automática de fechas está desactivada. La tabla `Calendario` cumple esa función y así no se crea una tabla de fechas oculta por cada columna de fecha.

### Columnas de orden

Cuatro columnas de texto se ordenan con otra columna, para que los ejes y las tablas no queden en orden alfabético:

| Columna | Se ordena por | Efecto |
| :--- | :--- | :--- |
| `Dim_Catalogo[Catalogo_Corto]` | `Orden_Monto` | Los catálogos salen de mayor a menor monto en los segmentadores |
| `Dim_Catalogo[Grupo_Resumen]` | `Orden_Grupo` | En las barras del resumen, los catálogos van de mayor a menor monto y el grupo de los pequeños queda al final |
| `Dependencia[Rango_Participacion]` | `Orden_Rango` | El histograma va de `0-20%` a `80-100%` |
| `Calidad_Datos[Chequeo]` | `Paso` | La tabla sigue el orden en que el ETL aplica cada chequeo |

`Catalogo_Corto` es el nombre del catálogo en una frase corta ("Computadoras y escáneres" para "COMPUTADORAS DE ESCRITORIO, COMPUTADORAS PORTÁTILES Y ESCÁNERES"). Lo genera el pipeline desde `CATALOGOS_CORTOS` en `configuracion.py`.

### Columnas calculadas

El pipeline deja los textos en mayúsculas y sin tildes, como llegan del portal. Estas columnas calculadas los escriben como se leen en los visuales, y las tablas de `Outputs/powerbi/` quedan tal como las genera el pipeline:

| Columna | Valores |
| :--- | :--- |
| `Ordenes[Modalidad]` | `Gran Compra` o `Compra ordinaria`, según `Tipo_Procedimiento` |
| `Ordenes[Motivo]` | El motivo de la orden atípica en minúsculas y con tildes ("Muchas órdenes el mismo día") |
| `Dim_Region[Departamento]` | El nombre del departamento con tildes ("Áncash", "San Martín") |
| `Dim_Entidad[Tipo]` | El tipo de entidad en una frase corta; las 6 entidades sin tipo en el padrón quedan como `No determinado` |
| `Calidad_Datos[Resultado]` | `Sin hallazgos` si el chequeo no afectó filas, `Con seudónimo` en el paso de personas naturales, `Tratado` en los chequeos de RUC y `Corregido` en el resto |

`Dim_Catalogo[Grupo_Resumen]` es otra columna calculada. Repite el nombre corto de los 11 catálogos que tienen al menos el 1% del monto, y a los otros 19 los junta en `Otros 19 catálogos`. El número sale de contar los catálogos con menos del 1%, así que se ajusta solo cuando cambian los datos. `Orden_Grupo`, oculta, le da el orden.

### Tabla Calendario

```dax
Calendario =
VAR FechaMinima = DATE ( YEAR ( MIN ( Ordenes[Fecha] ) ), 1, 1 )
VAR FechaMaxima = EOMONTH ( MAX ( Pronostico_Total[Fecha] ), 0 )
RETURN
    ADDCOLUMNS (
        SELECTCOLUMNS ( CALENDAR ( FechaMinima, FechaMaxima ), "Fecha", [Date] ),
        "Anio", YEAR ( [Fecha] ),
        "Mes_Num", MONTH ( [Fecha] ),
        "Mes", FORMAT ( [Fecha], "mmm" ),
        "Mes_Inicio", DATE ( YEAR ( [Fecha] ), MONTH ( [Fecha] ), 1 ),
        "Anio_Mes", FORMAT ( [Fecha], "yyyy-mm" )
    )
```

El calendario llega hasta el último mes pronosticado (mayo de 2027), así que el monto real y el pronóstico comparten el mismo eje. Los gráficos mensuales usan `Mes_Inicio`, una fecha por mes, para que el eje sea continuo y no muestre una barra de desplazamiento. El segmentador de año oculta 2027, que solo tiene pronósticos.

## 2. Medidas DAX

Las medidas están en la tabla `_Medidas`, una tabla sin filas con una sola columna oculta, para separarlas de las columnas del modelo. Cada grupo de esta sección es una carpeta (`1. Montos base`, `2. Concentración` y así hasta `8. Colores`), y las medidas principales tienen una descripción que Power BI muestra al pasar el cursor.

### Montos base

```dax
Monto = SUM ( Ordenes[Total] )

Monto (millones) = DIVIDE ( [Monto], 1000000 )

Órdenes = COUNTROWS ( Ordenes )

Entidades = DISTINCTCOUNT ( Ordenes[RUC_Entidad] )

Proveedores = DISTINCTCOUNT ( Ordenes[Proveedor_ID] )

Ticket Mediano = MEDIAN ( Ordenes[Total] )

Participación en el Monto = DIVIDE ( [Monto], CALCULATE ( [Monto], ALLSELECTED () ) )

% Gran Compra =
DIVIDE ( CALCULATE ( [Monto], Ordenes[Tipo_Procedimiento] = "GRAN COMPRA" ), [Monto] )

Departamentos con Compras =
COUNTROWS (
    FILTER ( SUMMARIZE ( Ordenes, Dim_Entidad[Region] ), Dim_Entidad[Region] <> "NO DETERMINADO" )
)

Proveedores Persona Natural =
CALCULATE ( [Proveedores], LEFT ( Ordenes[Proveedor_ID], 3 ) = "PN-" )
```

`Monto` usa `Total`, que incluye el IGV, porque es lo que paga la entidad. El ticket usa la mediana. El promedio (S/ 16 894) lo arrastran las órdenes más grandes y la orden típica es de S/ 2 700. `Monto Soles` repite `Monto` con el formato `#,0`, para las tablas que ya dicen "S/" en el encabezado.

### Concentración

El índice de Herfindahl-Hirschman (HHI) es la suma de los cuadrados de la participación de cada proveedor en el monto. Vale 1 si un solo proveedor vende todo y se acerca a 0 cuando el monto se reparte entre muchos. Los umbrales vienen de las guías de fusiones horizontales de 2010 del DOJ y la FTC de Estados Unidos, pasados a la escala de 0 a 1. Por debajo de 0.15 el mercado no tiene concentración, entre 0.15 y 0.25 la concentración es moderada y desde 0.25 es alta.

```dax
HHI =
VAR Total = [Monto]
RETURN
    IF (
        Total > 0,
        SUMX (
            VALUES ( Ordenes[Proveedor_ID] ),
            DIVIDE ( CALCULATE ( SUM ( Ordenes[Total] ) ), Total ) ^ 2
        )
    )

HHI Nacional =
VAR Total = [Monto]
RETURN
    DIVIDE ( SUMX ( VALUES ( Ordenes[Catalogo] ), [HHI] * [Monto] ), Total )

HHI por Departamento =
VAR Total = [Monto]
RETURN
    DIVIDE (
        SUMX ( SUMMARIZE ( Ordenes, Ordenes[Catalogo], Dim_Entidad[Region] ), [HHI] * [Monto] ),
        Total
    )
```

`HHI` solo tiene sentido dentro de un catálogo: sumar participaciones de computadoras y de pañales en un mismo índice mezclaría mercados distintos. Por eso las dos medidas que se muestran calculan el HHI de cada catálogo y lo promedian según su monto. `HHI Nacional` mide la competencia en todo el país. `HHI por Departamento` la mide dentro de cada departamento, que es el mercado al que en la práctica accede una entidad: computadoras y escáneres tiene 690 proveedores en el país, pero solo 86 venden a entidades de Tumbes. Sin filtros, el primero vale 0.021 y el segundo 0.056, casi el triple.

```dax
CR4 =
VAR Total = [Monto]
VAR Top4 = TOPN ( 4, VALUES ( Ordenes[Proveedor_ID] ), CALCULATE ( SUM ( Ordenes[Total] ) ), DESC )
RETURN
    DIVIDE ( SUMX ( Top4, CALCULATE ( SUM ( Ordenes[Total] ) ) ), Total )

Proveedor Líder =
VAR Lider = TOPN ( 1, VALUES ( Ordenes[Proveedor_ID] ), CALCULATE ( SUM ( Ordenes[Total] ) ), DESC )
RETURN
    IF (
        [Monto] > 0,
        CONCATENATEX (
            Lider,
            LOOKUPVALUE ( Dim_Proveedor[Proveedor_Rotulo], Dim_Proveedor[Proveedor_ID], Ordenes[Proveedor_ID] ),
            ", "
        )
    )

Participación del Líder =
DIVIDE ( MAXX ( VALUES ( Ordenes[Proveedor_ID] ), CALCULATE ( SUM ( Ordenes[Total] ) ) ), [Monto] )

Monto en Concentración Alta =
SUMX ( VALUES ( Ordenes[Catalogo] ), IF ( [HHI por Departamento] >= 0.25, [Monto] ) )

Catálogos en Concentración Alta =
COUNTROWS ( FILTER ( VALUES ( Ordenes[Catalogo] ), [HHI por Departamento] >= 0.25 ) )
```

`Monto en Concentración Moderada` y `Catálogos en Concentración Moderada` repiten la lógica con el tramo de 0.15 a 0.25, y `Catálogos sin Concentración` cuenta los que quedan por debajo de 0.15. `Monto sin Concentración` es el monto menos los otros dos tramos. La clasificación usa el HHI por departamento, que es la competencia que enfrenta cada entidad. En estos datos los dos criterios marcan con concentración alta los mismos nueve catálogos, y el de departamento pasa otros cinco de sin concentración a concentración moderada.

### Territorio

```dax
% Compra Local =
DIVIDE (
    CALCULATE ( [Monto], Ordenes[Compra_Local] = 1 ),
    CALCULATE ( [Monto], NOT ISBLANK ( Ordenes[Compra_Local] ) )
)

% Monto Fuera de Lima =
DIVIDE (
    CALCULATE ( [Monto], Dim_Entidad[Ambito] = "REGIONES" ),
    CALCULATE ( [Monto], Dim_Entidad[Ambito] <> "NO DETERMINADO" )
)

% Proveedor de Lima =
DIVIDE (
    CALCULATE ( [Monto], Ordenes[Region_Proveedor] IN { "LIMA", "CALLAO" } ),
    CALCULATE ( [Monto], Ordenes[Region_Proveedor] <> "NO DETERMINADO" )
)
```

`Compra_Local` vale 1 si la entidad y el proveedor están en el mismo departamento, 0 si están en departamentos distintos y queda vacío si falta alguno de los dos. El denominador excluye esos casos. Lima y Callao cuentan como un solo territorio, porque una entidad del Callao que compra a un proveedor de Lima compra en su propia ciudad.

### Dependencia y alertas

```dax
Pares = COUNTROWS ( Dependencia )

Pares Evaluables = CALCULATE ( [Pares], Dependencia[Evaluable] = 1 )

Pares con Dependencia Alta = CALCULATE ( [Pares], Dependencia[Dependencia_Alta] = 1 )

% Pares con Dependencia Alta = DIVIDE ( [Pares con Dependencia Alta], [Pares Evaluables] )

Entidades con Dependencia Alta =
CALCULATE ( DISTINCTCOUNT ( Dependencia[RUC_Entidad] ), Dependencia[Dependencia_Alta] = 1 )

Monto del Par = SUM ( Dependencia[Monto] )

Monto en Dependencia Alta = CALCULATE ( SUM ( Dependencia[Monto] ), Dependencia[Dependencia_Alta] = 1 )

% Monto en Dependencia Alta =
DIVIDE (
    CALCULATE ( SUM ( Dependencia[Monto] ), Dependencia[Dependencia_Alta] = 1 ),
    CALCULATE ( SUM ( Dependencia[Monto] ), Dependencia[Evaluable] = 1 )
)

Monto con Alerta = CALCULATE ( [Monto], Dim_Proveedor[Alerta_Proveedor] <> "SIN ALERTA" )

% Monto con Alerta = DIVIDE ( [Monto con Alerta], [Monto] )

Proveedores con Alerta = CALCULATE ( [Proveedores], Dim_Proveedor[Alerta_Proveedor] <> "SIN ALERTA" )
```

`Dependencia` tiene una fila por par entidad-catálogo con su proveedor principal y la parte del monto que se lleva en todo el periodo. Es un resumen precalculado que no se relaciona con el calendario, así que sus cifras no cambian con el filtro de año. Sí responden al catálogo, al departamento y al tipo de entidad. Un par es evaluable con al menos 10 órdenes, porque con dos órdenes cualquier proveedor tiene el 50% o el 100%.

`Alerta_Proveedor` resume el estado y la condición del RUC en el padrón de SUNAT de noviembre de 2026: `NO FIGURA EN EL PADRON`, `BAJA PROVISIONAL POR OFICIO`, `NO HABIDO`, `NO HALLADO`, `PENDIENTE` o `SIN ALERTA`.

### Órdenes atípicas (Isolation Forest)

```dax
Órdenes Atípicas = CALCULATE ( [Órdenes], Ordenes[Es_Anomalia] = 1 )

% Órdenes Atípicas = DIVIDE ( [Órdenes Atípicas], [Órdenes] )

Monto en Atípicas = CALCULATE ( [Monto], Ordenes[Es_Anomalia] = 1 )

% Monto en Atípicas = DIVIDE ( [Monto en Atípicas], [Monto] )

Enlace Orden =
VAR NumeroOrden = SELECTEDVALUE ( Ordenes[ID_Orden_Compra] )
VAR EsPersonaJuridica = LEFT ( SELECTEDVALUE ( Ordenes[Proveedor_ID] ), 3 ) <> "PN-"
RETURN
    IF (
        NOT ISBLANK ( NumeroOrden ) && EsPersonaJuridica,
        "https://apps1.perucompras.gob.pe//OrdenCompra/obtenerPdfOrdenPublico?ID_OrdenCompra="
            & NumeroOrden & "&ImprimirCompleto=1"
    )
```

`Enlace Orden` tiene la categoría de datos URL web, así que la tabla de órdenes atípicas lo muestra como un ícono que abre el PDF público de la orden. El pipeline extrae `ID_Orden_Compra` de la URL que publica Perú Compras y no guarda la URL completa, que repetiría el mismo texto en cada fila. El enlace solo aparece cuando el proveedor es persona jurídica, porque el PDF muestra el nombre del proveedor y anularía el seudónimo de las personas naturales. La medida reconoce a la persona natural por el prefijo `PN-` de `Ordenes[Proveedor_ID]`, ya que los filtros sobre la tabla de hechos no suben a `Dim_Proveedor`. La variable se llama `NumeroOrden` porque `Id` es una palabra reservada de DAX.

### Pronóstico

```dax
Monto Real =
IF (
    ISCROSSFILTERED ( Dim_Catalogo ),
    SUM ( Pronostico[Monto_Real] ),
    SUM ( Pronostico_Total[Monto_Real] )
)

Pronóstico XGBoost =
IF (
    ISCROSSFILTERED ( Dim_Catalogo ),
    SUM ( Pronostico[Pronostico_Modelo] ),
    SUM ( Pronostico_Total[Pronostico_Modelo] )
)

Pronóstico Futuro = IF ( NOT ISBLANK ( [Pronóstico Inferior] ), [Pronóstico XGBoost] )

WAPE Total Mensual =
CALCULATE ( MAX ( Metricas_Pronostico[WAPE] ), Metricas_Pronostico[Nivel] = "Total mensual" )
```

`Pronóstico Inferior` y `Pronóstico Superior` siguen el mismo patrón que `Pronóstico XGBoost`. Sin un catálogo elegido, las medidas leen `Pronostico_Total`, que tiene su propio intervalo. Sumar los intervalos de 14 series daría un rango demasiado ancho, porque los errores de los catálogos no se mueven juntos. `WAPE por Catálogo` filtra el nivel `Por catálogo`.

### Gráficos SVG

Las tarjetas de cifras, el mapa y algunos gráficos son medidas que devuelven una imagen SVG como texto (`data:image/svg+xml;utf8,...`) con la categoría de datos URL de imagen. Un visual de imagen las muestra y, como son medidas, cambian con los filtros igual que cualquier gráfico. Están en la carpeta `7. Gráficos SVG`.

| Medida | Página | Qué dibuja |
| :--- | :--- | :--- |
| `Tarjeta Monto`, `Tarjeta Órdenes`, `Tarjeta Entidades`, `Tarjeta Proveedores` | Resumen | La cifra, su rótulo y una nota. La del monto lleva una línea con el monto de cada mes |
| `Nivel Sin Concentración`, `Nivel Moderado`, `Nivel Alto` | Concentración | Catálogos de cada nivel, una barra con su parte del monto y ese porcentaje |
| `Mapa Compra Local` | Territorio | Mapa de cuadrícula con un cuadro por departamento, coloreado según su compra local |
| `Detalle Departamento` | Territorio | Cifras del departamento elegido (o de todo el país) y a quién le compra: proveedores locales, de Lima o Callao o de otro departamento |
| `Extremos Compra Local` | Territorio | Los cinco departamentos con más y con menos compra local |
| `Tarjeta Pares Dependencia`, `Tarjeta Entidades Dependientes`, `Tarjeta Monto Dependencia`, `Tarjeta Proveedores Alerta` | Dependencia | Pares con dependencia alta, entidades que dependen, monto de esos pares y proveedores con alerta |
| `Tarjeta Atípicas Órdenes`, `Tarjeta Atípicas Monto` | Atípicos | Parte de las órdenes y del monto que son atípicas |
| `Intervalos Pronóstico` | Pronóstico | Un punto por mes futuro con el pronóstico y una barra con el rango probable |
| `Barras WAPE` | Pronóstico | Error de XGBoost y de las tres reglas simples, del total mensual o por catálogo |
| `Recorrido Datos` | Calidad de datos | Las cinco etapas del pipeline con su cifra principal |

En el mapa, cada cuadro lleva el código ISO 3166-2 del departamento y su porcentaje de compra local, y se ubica según su posición en el país. El color va en cinco tramos de un mismo índigo, con cortes en 10%, 20%, 30% y 50%, y así se distinguen tanto el Callao (80.2%) y Lima (79.5%) como Amazonas (2.9%). El mapa siempre muestra todos los departamentos y responde al año, al catálogo y al tipo de entidad; el departamento elegido en el filtro se marca con un borde naranja. No necesita iniciar sesión ni conexión a internet, y Callao o Tumbes tienen el mismo tamaño que Loreto.

`Extremos Compra Local` ignora el filtro de departamento a propósito, porque compara a todos. `Barras WAPE` lee el botón `Por catálogo` / `Total mensual` de la página con `SELECTEDVALUE ( Metricas_Pronostico[Nivel], "Total mensual" )`.

Las cifras de `Recorrido Datos` (59 archivos, 523 660 filas, 7 hallazgos, 23 chequeos, 11 tablas) están escritas en la medida. Salen de `registro_lectura.csv`, `Calidad_Datos.csv` y la tabla de hechos, y hay que actualizarlas cuando se agregan meses.

La carpeta `8. Colores` tiene tres medidas que devuelven un color: `Color Concentración` pinta cada punto de la dispersión según su nivel de HHI, y `Fondo Resultado` y `Tinta Resultado` dan a la columna `Resultado` de la tabla de calidad el aspecto de una etiqueta.

Dentro de una URL de datos, `%` y `#` se escriben `%25` y `%23`, por eso los colores del SVG van en `rgb()`. Las coordenadas con decimales pasan a texto con la cultura del modelo (`es-PE`), que usa el punto decimal que pide SVG. La fuente es Segoe UI, que viene con Windows.

### Formatos

| Medida | Formato |
| :--- | :--- |
| Montos | `"S/ "#,0` |
| `Monto Soles`, `Monto del Par` (tablas con la moneda en el encabezado) | `#,0` |
| Montos en millones | `#,0.0` |
| Conteos | `#,0` |
| Porcentajes y WAPE | `0.0%` |
| `HHI`, `HHI Nacional`, `HHI por Departamento` | `0.000` |

## 3. Páginas del dashboard

Todas las páginas tienen un menú lateral índigo a la izquierda, con el nombre del dashboard, el navegador de páginas (la activa va resaltada) y, debajo, los filtros: año (`Calendario[Anio]`), catálogo (`Dim_Catalogo[Catalogo_Corto]`), departamento (`Dim_Region[Departamento]`) y tipo de entidad (`Dim_Entidad[Tipo]`). Los filtros están sincronizados en las páginas 1 a 5, de modo que una selección se mantiene al cambiar de página. El de año oculta 2027, que solo tiene pronósticos, y el de catálogo oculta `OTROS CATALOGOS`. En la página de pronóstico el menú tiene el filtro de serie, y en la de calidad de datos, notas sobre las fuentes. Al pie del menú está el periodo de los datos.

A la derecha, cada página tiene su título, una línea de contexto y los visuales en tarjetas blancas sobre un plano gris claro. Ningún visual usa doble eje: dos medidas con escalas distintas van en gráficos separados.

Cada página responde a una pregunta distinta y tiene su propia disposición. El resumen abre con cuatro cifras, concentración con los tres niveles del HHI, territorio con el mapa y atípicos con la bandeja de órdenes para revisar.

### Sistema visual

| Color | Hex | Uso |
| :--- | :--- | :--- |
| Índigo | `#4C5FD5` | Serie principal: montos, órdenes, gran compra, monto real |
| Naranja | `#F08C3A` | Segunda serie y acento: compra ordinaria, pronóstico, pares con 80% o más, departamento elegido |
| Escala de índigos | `#E6E9FB`, `#C3CAF4`, `#8E9BE8`, `#4C5FD5`, `#2C3A99` | Mapa de compra local y niveles de concentración |
| Gris | `#C5CAD6` | Referencias: las reglas simples del pronóstico y el intervalo |
| Menú | `#1C2550` | Fondo del menú lateral; `#34407A` en la página activa |
| Plano | `#F3F4F8` | Fondo de la página, detrás de las tarjetas |

Los gráficos con dos series o más llevan leyenda. Los textos van en tintas neutras (`#151A2E` y `#5B6478`) y el color de cada serie se usa solo en sus marcas. En las barras de catálogos del resumen, cada catálogo va en índigo y el grupo de los pequeños en gris, para que se vea que es una suma.

El menú y las tarjetas son la imagen de fondo de cada página, dibujada a doble resolución. Si se mueve un visual, hay que redibujar el fondo con las nuevas posiciones. El tema `TemaPeruCompras.json` contiene la paleta, las fuentes (Segoe UI y Segoe UI Semibold) y el estilo de tablas, segmentadores y tarjetas.

### Página 1: Resumen

- Cuatro tarjetas SVG: monto comprado con su línea mensual, órdenes con el ticket mediano, entidades con el número de departamentos y proveedores con cuántos son personas naturales.
- Columnas apiladas: `Monto (millones)` por `Calendario[Anio]` y `Ordenes[Modalidad]`, con el total encima de cada año. 2026 llega hasta noviembre.
- Barras: `Participación en el Monto` por `Dim_Catalogo[Grupo_Resumen]`. Los 11 catálogos con al menos el 1% del monto tienen su propia barra y los otros 19 van juntos al final. El tooltip muestra el monto en millones y las órdenes.

![Página de resumen](capturas/01_resumen.png)

### Página 2: Concentración

- Tres tarjetas con los niveles de concentración: catálogos de cada nivel y su parte del monto.
- Dispersión: un punto por catálogo con `Proveedores` en el eje horizontal (escala logarítmica), `HHI por Departamento` en el vertical, `Monto (millones)` como tamaño y `Color Concentración` como color. Los nueve catálogos con concentración alta tienen menos de 20 proveedores.
- Barras: `HHI por Departamento` de los catálogos con HHI de 0.25 o más.

![Página de concentración](capturas/02_concentracion.png)

### Página 3: Territorio

- Mapa de cuadrícula `Mapa Compra Local`.
- `Detalle Departamento`: monto, entidades, proveedores y compra local del departamento elegido en el filtro, o de todo el país si no hay ninguno, con una barra que reparte su monto entre proveedores locales, de Lima o Callao y de otro departamento.
- `Extremos Compra Local`: los cinco departamentos con más compra local y los cinco con menos.

![Página de territorio](capturas/03_territorio.png)

### Página 4: Dependencia

- Cuatro tarjetas: pares con dependencia alta, entidades que dependen de un proveedor en algún catálogo, monto de esos pares y proveedores con alerta en el padrón.
- Histograma: `Pares Evaluables` por `Dependencia[Rango_Participacion]`. El tramo de 80% a 100% va en naranja.
- Tabla filtrada a `Dependencia_Alta = 1` y ordenada por monto: entidad, catálogo, proveedor principal, su parte y el monto del par.

![Página de dependencia](capturas/04_dependencia.png)

### Página 5: Atípicos

- Tabla filtrada a `Es_Anomalia = 1` y ordenada por monto: orden, entidad, proveedor, motivo, monto y el enlace al PDF, que solo aparece si el proveedor es persona jurídica.
- Dos tarjetas: parte de las órdenes (1.0%) y parte del monto (32.3%) que son atípicas. Son pocas órdenes, pero de montos altos.
- Barras: `Órdenes Atípicas` por `Ordenes[Motivo]`. Un clic en una barra filtra la tabla.
- Línea: `Órdenes Atípicas` por mes.

![Página de atípicos](capturas/05_atipicos.png)

### Página 6: Pronóstico

- Línea: `Monto Real` (índigo continuo), `Pronóstico XGBoost` (naranja discontinuo) y el intervalo de `Pronóstico Inferior` a `Pronóstico Superior` (gris punteado). Los 12 meses de la evaluación muestran el pronóstico a un mes que se hizo sin ver ese mes; los seis meses siguientes, el pronóstico futuro.
- `Intervalos Pronóstico`: pronóstico y rango probable de los próximos seis meses.
- `Barras WAPE`: error de cada modelo, con dos botones para verlo en el total mensual o por catálogo.
- Filtro `Dim_Catalogo[Serie_Pronostico_Corto]` en el menú: con una serie elegida, las medidas muestran solo ese catálogo.

![Página de pronóstico](capturas/06_pronostico.png)

### Página 7: Calidad de datos

- `Recorrido Datos`: descarga, lectura, limpieza, validación y modelo, con la cifra de cada etapa.
- Tabla `Calidad_Datos`: cada chequeo del ETL en el orden en que se aplica, las filas o RUC afectados, el resultado y el tratamiento.
- Notas en el menú sobre las fuentes, los límites del análisis y la seudonimización de personas naturales.

![Página de calidad de datos](capturas/07_calidad_datos.png)

Las tablas de las páginas 4 y 5 muestran proveedores. Los que no son persona jurídica aparecen con un seudónimo (`PERSONA NATURAL 015`), así que las capturas no exponen nombres ni RUC de personas naturales.

## 4. Valores de control

Sin filtros, las medidas deben coincidir con los resultados del pipeline. Una diferencia suele venir de un tipo de dato o una relación mal configurada. Estos valores se comprobaron con una consulta DAX sobre el modelo actualizado.

| Medida | Valor esperado |
| :--- | ---: |
| `Órdenes` | 523 660 |
| `Monto` | S/ 8 846 682 256 |
| `Entidades` | 2 356 |
| `Proveedores` | 3 569 |
| `Ticket Mediano` | S/ 2 700 |
| `Departamentos con Compras` | 25 |
| `Proveedores Persona Natural` | 865 |
| `% Gran Compra` | 58.6% |
| `HHI Nacional` | 0.021 |
| `HHI por Departamento` | 0.056 |
| `Catálogos en Concentración Alta` | 9 |
| `% Compra Local` | 50.4% |
| `% Monto Fuera de Lima` | 53.2% |
| `Pares Evaluables` | 7 325 |
| `Pares con Dependencia Alta` | 131 |
| `Entidades con Dependencia Alta` | 127 |
| `% Monto en Dependencia Alta` | 2.5% |
| `% Monto con Alerta` | 3.5% |
| `Proveedores con Alerta` | 505 |
| `Órdenes Atípicas` | 5 237 |
| `% Monto en Atípicas` | 32.3% |
| `WAPE Total Mensual` (XGBoost global) | 25.0% |

Los valores corresponden a las órdenes de enero de 2022 a noviembre de 2026 y al padrón RUC de noviembre de 2026, y cambian con cada mes que se publica.
