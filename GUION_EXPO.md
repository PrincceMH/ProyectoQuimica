# Guion de la exposición — Plantas Medicinales del Perú

Duración sugerida: 8 a 10 minutos de demostración y 3 a 5 de preguntas. Una persona habla y otra
maneja el mouse.

## Antes de empezar (la víspera y 10 minutos antes)

1. La víspera, con internet: `python scripts/precargar_demo.py` y luego
   `python scripts/regenerar_con_modelo_principal.py`. Así las fichas y enfermedades de la demo salen
   al instante y fueron redactadas por el modelo principal.
2. Abre la app: `.venv\Scripts\streamlit run app.py`. Comprueba que la barra lateral diga «IA activa:
   Gemini».
3. Plan B si falla el internet: no pasa nada. Las fichas marcadas «Ficha disponible» y las enfermedades de
   la demo se abren desde la caché. Evita buscar plantas nuevas en vivo.
4. Deja descargados el PDF de la muña y el de diabetes como respaldo (carpeta `salidas/`).

## Orden de la demostración

### 1. Inicio (30 s)

**Mostrar:** la pantalla de inicio con el encabezado y las «Fichas disponibles».

**Decir:** «Es una aplicación que, para una planta medicinal peruana, reúne en una sola ficha su
taxonomía, dónde crece, qué compuestos tiene, la estructura de su principio activo y la evidencia
científica de PubMed. La regla es que la IA nunca es la fuente: solo resume y traduce lo que
descargamos de bases de datos reales.»

### 2. Catálogo (1 min)

**Mostrar:** menú «Catálogo de plantas». Filtra por origen «Nativa» y luego por la enfermedad
«13.53 Resfríos (gripe)». Muestra una tarjeta (foto, autor y licencia, región, enfermedades).

**Decir:** «Son 50 plantas del Perú con foto de iNaturalist, con su autor y licencia. Se filtran por
región, origen y enfermedad según el capítulo 13 del libro. Agregar una planta nueva es añadir una
fila a un archivo CSV, sin tocar el código.» Pulsa «Ver ficha» en la **Muña**.

### 3. Ficha de la muña, pestaña por pestaña (4 min)

Arriba (cabecera): **Decir:** «Muña, *Minthostachys mollis*. La taxonomía está verificada en GBIF y
el resumen lo redactó la IA solo con las fuentes. Aquí los cinco indicadores: 21 papers en PubMed,
evidencia máxima media, 40 compuestos, 268 registros en el Perú entre 980 y 4 500 m de altitud.»

| Pestaña | Qué mostrar | Qué decir (1-2 frases) |
|---|---|---|
| **1 · Taxonomía e imagen** | Tabla de clasificación y galería | «Taxonomía de GBIF con el autor del nombre y los sinónimos que usamos para buscar en PubMed. La foto principal muestra la planta completa; cada foto tiene autor y licencia.» |
| **2 · Hábitat** | Mapa centrado en el Perú y barras por departamento | «Cada punto es un registro georreferenciado de GBIF. La muña se concentra en la sierra: Cajamarca, Áncash y Cusco, con una altitud mediana de 2 767 m.» |
| **3 · Composición química** | Grupos químicos y verificación cruzada | «Los compuestos vienen de LOTUS/Wikidata y los cruzamos con PubMed: 20 están confirmados en papers, 19 solo figuran en la base de datos. Detectamos un posible error de la base, el etinilestradiol, un estrógeno sintético que no es de la planta, y lo marcamos en vez de borrarlo.» |
| **4 · Estructura** | 2D, 3D (girarla con el mouse) y tabla fisicoquímica | «El principio activo prioritario es la pulegona, el compuesto confirmado en más papers. Estructura 2D y 3D de PubChem, y propiedades como el peso molecular (152,23 g/mol) y la regla de Lipinski.» |
| **5 · Propiedades** | Propiedades con su nivel de evidencia y los PMID | «Cada propiedad cita los PMID que la respaldan y se puede abrir el paper. La evidencia es mayormente baja: estudios *in vitro* y en animales, sin ensayos en humanos. Lo decimos con claridad.» |
| **6 · Evidencia científica** | Gráfico por año, tabla filtrable y una tarjeta de paper | «Son los papers reales de PubMed en inglés, con año, tipo de estudio y nivel de evidencia. Se pueden filtrar por año, idioma y nivel.» |

Cierra la ficha con el aviso: «Es información educativa; no reemplaza la consulta médica.»

### 4. Plantas por enfermedad: diabetes (2 min)

**Mostrar:** menú «Plantas por enfermedad», botón rápido **Diabetes** (tema 13.23). Baja por el
ranking, la justificación, el plan de acción y las señales de alarma.

**Decir:** «Aquí invertimos la pregunta: dado un tema del libro, ¿qué plantas del catálogo tienen
más evidencia? Para diabetes el programa evaluó 10 plantas y 747 papers; las ordena por nivel de
evidencia y luego por número de papers, y la IA solo justifica ese orden citando PMID. El plan de
acción es educativo y el paso 1 siempre es la evaluación médica. Se muestran también las señales
de alarma y las precauciones.» Pulsa «Ver ficha» de una planta para mostrar que se conecta con la
ficha.

*(Los números cambian si se actualiza el análisis: confírmalos en pantalla antes de decirlos.)*

### 5. PDF (1 min)

**Mostrar:** al final de la página pulsa «Descargar informe PDF» y ábrelo.

**Decir:** «El mismo análisis se descarga como informe PDF con el diseño de la ficha, con portada,
ranking, plan de acción y referencias en formato Vancouver. También hay versión en Markdown.»
Muestra también el PDF de la muña si hay tiempo (estructura y tablas).

### 6. Cierre (30 s)

**Decir:** «La app une datos de GBIF, iNaturalist, LOTUS, PubChem y PubMed, y usa IA solo para
resumir y traducir con cada afirmación respaldada por un PMID real. Tiene límites que mostramos:
solo papers en inglés y evidencia a veces baja. Gracias.»

## Preguntas probables y respuestas cortas

**¿De dónde salen los datos?**
De bases de datos abiertas: taxonomía y registros de GBIF, fotos de iNaturalist con licencia Creative
Commons, compuestos de LOTUS/Wikidata, estructuras de PubChem y papers de PubMed. Región, origen y
enfermedades de cada planta vienen de nuestro CSV y del capítulo 13 del libro. Ningún dato científico
está escrito a mano en el código.

**¿Cómo se evita que la IA invente?**
Tres capas. Primero, la IA solo recibe los papers que descargamos de PubMed y debe citar sus PMID.
Segundo, el programa revisa cada PMID contra los descargados: si la IA cita uno inventado, esa
afirmación se descarta y la pantalla avisa «La IA propuso X afirmaciones sin respaldo y fueron
descartadas». Tercero, los datos duros (taxonomía, compuestos, cifras, mapa) nunca los escribe la IA:
vienen directo de las APIs. Esto está cubierto por pruebas automáticas.

**¿Cómo se cambia a ChatGPT?**
Se edita el archivo `.env`: `IA_PROVEEDOR=openai` y `OPENAI_API_KEY=` con la clave; se reinicia la app
y listo, sin tocar el código. Con `IA_PROVEEDOR=gemini` se vuelve a Gemini. Sin clave la app funciona
en modo SinIA: muestra todos los datos, pero sin resúmenes.

**¿Qué pasa si Gemini falla o se acaba la cuota?**
La app prueba automáticamente modelos de respaldo y muestra en «Detalles técnicos» cuál respondió. Si
ninguno responde, la ficha se muestra igual con los datos de las fuentes y no se guarda en la caché.

**¿Y si no hay internet durante la exposición?**
Usamos el modo expo: las fichas y enfermedades de la demo están guardadas en la caché local y se
abren al instante.

**¿Qué significa «Confirmado en papers»?**
Que el nombre del compuesto (o un sinónimo) aparece en el título o resumen de algún paper de esa
planta. No prueba que el compuesto cause un efecto; solo que la literatura lo menciona.

**¿Qué es «Datos limitados»?**
Un sello que aparece cuando una planta tiene menos de 5 papers o menos de 3 compuestos confirmados.
Avisa que hay poca información para sacar conclusiones, como pasa con el hercampuri.

**¿Cómo definen el nivel de evidencia?**
Alta: metaanálisis, revisión sistemática o ensayo clínico aleatorizado. Media: otros estudios en
humanos y revisiones narrativas. Baja: estudios en animales, *in vitro* y fitoquímicos.

**¿Por qué solo papers en inglés?**
Porque PubMed indexa casi toda la literatura en inglés y así la IA resume un corpus uniforme. Es una
limitación que declaramos: se pierde evidencia en español y portugués.

**¿Esto sirve para recetar o tratarse?**
No. Es una herramienta educativa. El plan de acción siempre empieza con evaluación médica y la app
muestra las señales de alarma y precauciones de cada tema.

**¿Cómo se agrega una planta?**
Se añade una fila al archivo `data/plantas_peru.csv` (nombre, familia, región, origen y claves de
enfermedad). La ficha se arma sola con las APIs. Está explicado en el README.

**¿Cómo se prueba que funciona?**
Con pruebas automáticas (`python -m pytest`) que no usan internet: simulan las respuestas de las APIs
y de Gemini y comprueban, entre otras cosas, que los PMID inventados se descartan.
