# Mercados Financieros: AFP Uno, Fondo E

Proyecto completo en Python: datos, curvas Nelson-Siegel, posiciones, valorización, figuras, tablas e informe LaTeX. Grupo de tres integrantes con dígitos verificadores 6, K y K. La asignación `(6+0+0)%7 = 6` corresponde a AFP Uno, Fondo E.

Corte económico: **septiembre de 2026**. Carteras observadas: enero de 2024 a junio de 2026. Julio, agosto y septiembre de 2026 son reconstrucciones con SIID. Fuentes descargadas el 9 de noviembre de 2026; documentación regulatoria complementada el 10 de noviembre. Ver fechas y huellas en `data/manifest_fuentes.csv`, procedencia API y documentos adjuntos.

## Revisión del 28 de noviembre

El gráfico de la pregunta 3 (archivo `p03_tasas_CMT`) usa las CMT a **3 meses, 2 años y 10 años** como referencias de corto, mediano y largo plazo, respectivamente. La selección está en `CMT_REFERENCIAS` en `codigo/analisis.py`. Los 120 cierres mensuales de las tres series están en `resultados/tablas/p03_series_grafico_CMT.csv`. La estimación de Nelson y Siegel usa la muestra completa de once madureces. El informe tiene portada UC, introducción y respuestas numeradas según el enunciado. La pregunta 21 vincula el análisis con las clases y las columnas de Jaime Casassus sobre el Fondo E.

La pregunta 6 compara las pendientes observadas y ajustadas en los 120 cierres (`p06_validacion_pendiente_mensual.csv`). La pregunta 8 presenta el valor de la UF, retornos mensuales y acumulados y la cantidad implícita de cuotas. La pregunta 9 presenta los tres subyacentes oficiales del sistema, el desglose de tasas en cámara y extranjera, la diferencia entre ese desglose y el subtotal publicado en septiembre de 2025 y los nocionales por sentido fijo (`p09_sistema_mensual_miles_de_millones_usd.csv`). El apéndice A reproduce la tabla completa de la pregunta 11, con 30 meses observados. El apéndice B añade los tres meses estimados de la pregunta 12. Todos los archivos tabulares quedan en `resultados/tablas/`.

## Instalación y ejecución

Descomprimir `Proyecto_Completo_Uno_E.zip`. El ZIP contiene la carpeta `Mercados_Financieros_Uno_E`. Se puede usar como carpeta independiente o copiar su contenido sobre la carpeta del paquete de datos anterior. Conservar la carpeta `data` completa y ejecutar desde donde está `main.py`.

En tu estructura de Windows, si conservas la carpeta del proyecto dentro de `Datos`:

```powershell
conda activate magister_economia
cd "C:\Users\bigna\Downloads\Mercados Financieros\Proyecto\Datos\Mercados_Financieros_Uno_E"
python -m pip install -r requirements.txt
python main.py --sin-pdf
```

Se requiere Python 3.10 o posterior. La primera instalación de dependencias usa internet. **La reproducción de datos, modelos, tablas y gráficos funciona sin conexión y sin claves.** La opción `--sin-pdf` produce el ZIP de Overleaf y el archivo LaTeX individual. La generación de estos archivos funciona sin instalar TeX en Windows.

Con una distribución TeX instalada se puede ejecutar `python main.py` para compilar también el PDF. Si LaTeX está instalado pero incompleto, revisar el registro de compilación o utilizar `--sin-pdf`. El PDF ya compilado está incluido en `informe/Informe_Uno_E.pdf`.

Opciones:

```powershell
python main.py --solo-datos
python main.py --usar-datos-procesados --sin-pdf
python empaquetar.py
python verificar_modelo.py
```

`main.py` regenera las bases desde los archivos originales, realiza 779 controles de datos y 27 controles financieros, estima las curvas, produce figuras y tablas y actualiza el informe. Un control fallido detiene la ejecución. `empaquetar.py` crea `Proyecto_Completo_Uno_E.zip` en la carpeta superior, excluyendo credenciales, cachés y temporales de TeX.

## Archivos y resultados

| Ruta | Contenido |
|---|---|
| `main.py` | Ejecución completa, sin descargas |
| `preparar_datos.py` | Lectura y validación de los datos originales |
| `descargar_datos.py` | Descarga opcional, separada del análisis |
| `codigo/curvas.py` | Nelson-Siegel y bootstrap de la curva par |
| `codigo/valoracion.py` | Calendarios, precios limpios, PV01 y cambios de valor |
| `codigo/analisis.py` | Cálculos de los incisos y generación de tablas y figuras |
| `codigo/reporte.py` | Cifras automáticas, informe y paquete de Overleaf |
| `data/raw/` | Respuestas originales, CSV, Excel, HTML y archivo de carteras |
| `data/processed/` | Bases limpias de la etapa de datos |
| `resultados/figuras/` | Todas las imágenes, en PNG de 300 dpi y PDF vectorial |
| `resultados/tablas/` | Tablas y resultados en CSV; tablas del informe en LaTeX |
| `resultados/diagnosticos/` | Controles, cifras resumen y compilación |
| `resultados/ejecucion.log` | Registro de la reproducción |
| `informe.tex` | Informe completo generado desde la plantilla |
| `informe/plantilla.tex` | Texto editable que se conserva al volver a ejecutar |
| `informe/configuracion.json` | Nombres, fecha, URL del código y autorización voluntaria |
| `docs/` | Enunciado, manual SP y normativa utilizada |

Los prefijos `p02`, `p03`, ..., `p21` identifican el inciso correspondiente. `p11_posiciones_observadas_por_anio.csv` contiene solo información publicada; `p12_posiciones_completas_por_anio.csv` incorpora los meses estimados y su origen. El detalle conserva las fechas exactas y las fechas modeladas por separado. Los CSV usan UTF-8 con BOM, punto decimal y coma como separador.

## Overleaf e informe

1. Subir `Overleaf_Informe_Uno_E.zip` como proyecto nuevo en Overleaf.
2. Elegir **pdfLaTeX** y `main.tex` como archivo principal.
3. Compilar. Las imágenes están en `resultados/figuras/`, y las tablas y cifras en `resultados/tablas/`.

Si el ZIP no se puede descargar, se puede subir `Informe_Uno_E_Autocontenido.tex` como archivo principal y elegir **LuaLaTeX**. El documento individual incorpora el logo, las 15 figuras vectoriales y todas las tablas. Python genera ambos formatos en la carpeta superior al proyecto.

Para cambiar el texto y después regenerar desde Python, editar `informe/plantilla.tex`. Para cambiar cifras o supuestos, editar el código y ejecutar `main.py`: las cifras, tablas y figuras del informe se actualizan automáticamente. Para editar directamente en Overleaf, modificar `main.tex`; esas ediciones no vuelven automáticamente a Python.

El enlace al repositorio de código y datos se configura en `informe/configuracion.json`. En Overleaf, el enlace está en `resultados/tablas/resultados_macros.tex`. En el archivo autocontenido, buscar `Autores`, `FechaInforme` y `EnlaceCodigo`. La autorización voluntaria del inciso 22 se omite por defecto; activarla solo con acuerdo de todos. El uso de IA se declara en el informe.

## Metodología y supuestos principales

- **Curvas:** once tasas CMT, último dato válido mensual, octubre de 2016 a septiembre de 2026; 120 x 11 = 1.320 observaciones. Tasas en porcentaje, madureces y tau en años. Tau es común a todos los meses; betas mensuales por mínimos cuadrados, grilla positiva y refinamiento local. Se compara con SVENPY01-30 en las cuatro fechas pedidas.
- **Par frente a cero:** se ajustan rendimientos par, no tasas cero. Para descontar se aplica un bootstrap semestral y se interpola el logaritmo de los factores de descuento. Treasury es una aproximación de SOFR: el swap spread no se estima.
- **Patas:** `tasa_pactada_del_fondo_swap` es lo que paga el fondo; la de la contraparte es lo que recibe. Pagar SOFR y recibir fija = compra fija. En SIID, compra variable = venta fija. `unidades` es nocional USD. No se usa `inversion` como nocional.
- **Datos observados:** 4.759 filas SOFR originales, de las cuales 15 tienen nocional cero y vencen en la propia fecha de la cartera. Se preservan en archivos de auditoría; quedan 4.744 registros mensuales activos. No se deduplican filas. Enero-marzo de 2024 son cero observado, no datos faltantes.
- **Extrapolación:** base junio de 2026. Se escalan compras y ventas por sus respectivos agregados SIID, por separado. Para mantener los plazos y ponderaciones del inciso 12 se supone una cartera sintética de plazo constante: se trasladan todas las fechas base el mismo número de días que el cierre. Se conservan vencimientos originales y modelados por separado. La duración congelada es el perfil de referencia de junio, no la sensibilidad repriciada bajo tasas distintas. Es una hipótesis de renovación entre cierres, con respaldo histórico limitado; no representa operaciones observadas.
- **Flujos:** principal semestral, con inicio y vencimiento exactos del registro, período final irregular si procede, ACT/360 para devengo y ACT/365 para horizontes de descuento. Se supone SOFR overnight compuesta bajo una sola curva de proyección y descuento. La pata flotante limpia por unidad es `1-D(T)`. No se supone SOFR fijada a seis meses. Se repite con pagos trimestrales y anuales para evaluar sensibilidad.
- **PV01:** positivo = ganancia por una caída de tasas. Diferencia central de +/-1 pb sobre toda la curva par, reconstruyendo descuentos. La convención de signo del VPB regulatorio es la contraria. La duración equivalente se normaliza por nocional o patrimonio, no por el valor cercano a cero del swap.
- **MTM:** cambio del precio limpio de la cartera inicial del mes, conservando sus contratos y dejando envejecer los vencimientos. No incluye carry, cupones, flujos intrames, financiación o garantías. Julio usa posiciones iniciales observadas de junio; solo agosto y septiembre usan posiciones iniciales estimadas. Esto explica por qué el sombreado de MTM difiere del de las carteras.
- **Contribución:** MTM USD por dólar de cierre SP, dividido por patrimonio inicial del mes; acumulación multiplicativa. Se compara nominal con nominal. No es una descomposición causal completa de la rentabilidad del fondo.
- **Afiliados:** el ejemplo de 1.000 UF y factor actuarial 15 es ilustrativo y no una estimación de perjuicio individual. Se explicitan comparación y supuestos.

## API de FRED y actualización opcional

La fotografía CMT incluida fue descargada por el grupo con `fredapi.Fred` el **9 de noviembre de 2026 a las 22:09 de Santiago**. Se verificaron las once series, su cobertura y huellas SHA-256. Los archivos están en `data/raw/fred_api/`; el CSV público previo se conserva como contraste.

Para una nueva descarga, copiar `FRED_API_KEY.env.example` como `FRED_API_KEY.env` y completar localmente:

```dotenv
FRED_API_KEY=SU_CLAVE_PERSONAL_DE_32_CARACTERES
```

```powershell
python descargar_datos.py --fred-api
python main.py --sin-pdf
```

La clave es personal: el archivo real se excluye del ZIP y del repositorio. No hace falta configurarla para reproducir la fotografía incluida. El script importa `from fredapi import Fred` y llama a `fred.get_series(...)` con fechas explícitas.

Para actualizar otras fuentes públicas existe `python descargar_datos.py --fuentes-publicas`. Las carteras históricas SP se descargan mediante el formulario oficial. Conservar los CSV originales y verificar su última fecha interna antes de cambiar la cartera base. Un archivo XML de cuadros agregados no sustituye los registros contractuales. Las futuras descargas se registran en `data/registro_actualizaciones.jsonl`.

## Fuentes y unidades

| Fuente | Uso y unidades |
|---|---|
| FRED, series DGS1MO, DGS3MO, DGS6MO, DGS1, DGS2, DGS3, DGS5, DGS7, DGS10, DGS20, DGS30 | CMT porcentuales; último dato no faltante de cada mes; se conserva fecha efectiva y calendario |
| Federal Reserve Board, `feds200628.csv` | SVENPY al 29/12/2023, 31/12/2024, 31/12/2025 y 30/09/2026 |
| SP, valores cuota y patrimonio | CLP por cuota y CLP; diez cierres entre diciembre 2025 y septiembre 2026 |
| SP, valores monetarios | UF en CLP/UF y dólar en CLP/USD; se usa lo publicado para cada cierre, también no hábil |
| SIID/BDE, DER_RES_POS_02 y DER_TAS_FP_STO_01 | 36 meses, octubre 2023-septiembre 2026; originales en millones de USD; exportación Excel para conservar precisión |
| SP, carteras históricas y manual | Originales anuales 2024-2026 dentro de `data/raw/sp_carteras/carteras_2024_2026_originales.zip`; se filtran Uno E y SFRUS$360 |
| SP, regímenes del 1 y 9 de abril y NCG 362 | Comparación regulatoria, LED, RCL, liquidez y garantías |

El SIID puede revisar los últimos meses. Sus agregados de tasas extranjeras tienen alcance más amplio que el filtro SOFR específico del fondo. Las conciliaciones respetan diferencias de redondeo de la fuente, con tolerancia de 100 USD, sin cambiar las cifras. Los datos de carteras se preservan sin modificar bytes, con fila y archivo de origen para auditoría. La fecha de inicio y vencimiento se extrae del nemotécnico según el manual SP; `plazo_economico` no se interpreta como vencimiento.

Las referencias y enlaces oficiales completos están en el informe y el manifiesto de fuentes. Los documentos regulatorios adicionales están en `docs/`. Los resultados son reproducibles para esta fotografía, y el grupo debe revisar y comprender los supuestos antes de entregar.
