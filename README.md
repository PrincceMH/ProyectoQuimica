# Plantas Medicinales del Perú

Aplicación web (Streamlit). Para una planta medicinal
peruana reúne taxonomía e imagen, hábitat en el Perú, composición química, estructura del
principio activo, propiedades curativas y evidencia científica (PubMed, ScienceDirect y Web of Science). Además, clasifica las
plantas por enfermedad según el capítulo 13 del libro «Química y medicina nutricional».

**Regla de oro:** la IA nunca es la fuente de los datos. Los datos vienen de GBIF, iNaturalist,
Wikidata (LOTUS), PubChem, PubMed (más ScienceDirect y Web of Science si hay clave) y del archivo `data/plantas_peru.csv`. La IA solo resume y
traduce, y cada afirmación debe citar un PMID real descargado de PubMed. Las afirmaciones con
PMID inventado se descartan y la app avisa cuántas fueron.

## Qué hace

| Página | Contenido |
|---|---|
| **Ficha de planta** | Búsqueda por nombre común o científico. Seis pestañas: taxonomía e imagen, hábitat (mapa interactivo del Perú con registros GBIF documentados o estimados y tabla por departamento), composición química (subpestañas: principios mayoritarios, comparación por departamento y de terpenos, calidad, extracción e instrumentación, cada dato con su frase del artículo), estructura 2D/3D del principio activo, propiedades con nivel de evidencia y evidencia científica. Descarga en PDF y Markdown. |
| **Catálogo de plantas** | Tarjetas de las 50 plantas del CSV, con filtros por región, origen, enfermedad y texto. «Ver ficha» abre la ficha. |
| **Plantas por enfermedad** | 81 enfermedades agrupadas por sistema (los 63 temas del cap. 13 del libro más las enfermedades comunes en el Perú), con buscador y accesos rápidos. Ranking de plantas por evidencia, análisis de la IA verificado con PMID, plan de acción educativo (el paso 1 siempre es la evaluación médica), señales de alarma, precauciones y otras plantas peruanas estudiadas. Descarga en PDF y Markdown. |

Sellos y niveles que verás en pantalla:

- **Evidencia alta / media / baja** (verde, ámbar, gris): alta = metaanálisis, revisión sistemática o
  ensayo clínico aleatorizado; media = otros estudios en humanos y revisiones narrativas; baja =
  animales, *in vitro* y fitoquímicos.
- **Datos limitados:** la ficha tiene menos de 5 papers o menos de 3 compuestos confirmados en
  papers. Se interpreta con cautela.
- **Confirmado en papers / Solo LOTUS / Posible error de la base de datos:** verificación cruzada de
  cada compuesto entre Wikidata (LOTUS) y PubMed.
- **Tipo de evidencia de cada propiedad o actividad:** metaanálisis, revisión sistemática, ensayo clínico en
  humanos, *in vivo*, *in vitro* o no determinado. Lo que solo tiene estudios *in vitro* o en animales lleva
  el aviso «Actividad observada en laboratorio/modelo animal — no comprobada en humanos». Cada propiedad cita textualmente el abstract.

## Criterios de calidad de la evidencia

- **Bases autorizadas:** PubMed (siempre; `NCBI_API_KEY` opcional), ScienceDirect (`ELSEVIER_API_KEY`) y
  Web of Science Starter (`WOS_API_KEY`). Cada una se activa sola si su clave está en `.env` o en los
  *secrets* de Streamlit; no hace falta tocar el código. No se usan otras bases ni se hace *scraping*.
- Los resultados se unen sin duplicados (DOI, luego PMID, luego título) y cada paper muestra solo las bases
  que realmente lo devolvieron. Un DOI `10.1016/` sin confirmación de la API de Elsevier lleva el sello
  «Elsevier — ScienceDirect sin verificar»; sin confirmación de Web of Science, «WoS: sin verificar».
- **Web of Science:** caché de consultas y tope local diario `WOS_DAILY_LIMIT` (50 por defecto). Al llegar
  al tope se deja de consultar y se informa «Límite de consultas alcanzado».
- **Estado de los conectores:** en la barra lateral, «Detalles técnicos» (estado, última consulta exitosa,
  consultas del día, restantes y caché). Las claves nunca se muestran. Prueba rápida:
  `python scripts/probar_bases.py`.
- **Criterios por módulo** (configurables en `config.py`):

  | Módulo | Cuartiles | Antigüedad |
  |---|---|---|
  | Composición, origen regional, principios activos, terpenos, aceites, extracción, instrumentación, calidad | Q1-Q3 | 5 años; 7 si no hay suficientes |
  | Propiedades medicinales y enfermedades | Q1-Q2 | 5 años; 7 si no hay suficientes |

  Los años se calculan con la fecha actual (nunca hay años fijos en el código).
- **Cuartil de la revista:** se cruza el ISSN (impreso y electrónico) con la lista SJR de SCImago
  (`data/sjr.csv`, columna «SJR Best Quartile»; si falta el ISSN, por nombre de revista). SJR solo verifica
  el cuartil: no es una base de búsqueda. Cada artículo indica cuartil, año de la edición SJR, categoría y
  fuente («SCImago Journal Rank»). Las revistas sin cuartil verificado se excluyen.
- Si ningún paper cumple, se muestra «No se encontró evidencia científica suficiente bajo los criterios de
  búsqueda establecidos» (o el mensaje equivalente por departamento); los filtros no se relajan y no se
  muestra ninguna cifra que no venga de un artículo.
- Cada sección con papers muestra el recuadro «Criterios de búsqueda» (bases, consulta, años, cuartiles y
  número de papers encontrados y que cumplen).

### Lista SJR

```powershell
python scripts/descargar_sjr.py          # o indica la edición: python scripts/descargar_sjr.py 2024
```

Si SCImago pide verificación de navegador, abre <https://www.scimagojr.com/journalrank.php?out=xls> en el
navegador, guarda el archivo como `data/sjr.csv` y escribe el año de la edición en `data/sjr_anio.txt`.

## Instalación (Windows)

Requiere Python 3.11 o superior (probado con 3.12). En PowerShell, dentro de la carpeta del proyecto:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Si PowerShell bloquea el `activate`, ejecuta una vez
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`. En macOS/Linux usa
`source .venv/bin/activate` y `cp .env.example .env`.

## Configuración de la IA

### Clave de Gemini (proveedor por defecto)

1. Entra a [Google AI Studio](https://aistudio.google.com/apikey) con una cuenta de Google y crea una
   clave de API (el nivel gratuito alcanza para la demo).
2. Abre el archivo `.env` y pega la clave: `GEMINI_API_KEY=tu_clave`. Sin espacios ni comillas.
3. Modelos: `GEMINI_MODELO=gemini-3.6-flash` es el principal. Si está saturado (error 503) o llega a
   su límite (429), la app prueba `GEMINI_MODELOS_RESPALDO` en orden. La barra lateral muestra
   «IA activa: Gemini» y, en «Detalles técnicos», qué modelo respondió y por qué hubo respaldo.

### Cambiar a ChatGPT (OpenAI)

Solo se edita el `.env`, sin tocar el código:

```
IA_PROVEEDOR=openai
OPENAI_API_KEY=tu_clave_de_openai
OPENAI_MODELO=gpt-6-luna
```

Reinicia la app. Para volver a Gemini: `IA_PROVEEDOR=gemini`. Sin ninguna clave la app funciona en
modo **SinIA**: muestra todos los datos de las fuentes, pero sin resúmenes ni traducciones.

### Bases bibliográficas

| Base | Variable en `.env` | Notas |
|---|---|---|
| PubMed | `NCBI_API_KEY` (opcional) | Activa siempre. |
| ScienceDirect | `ELSEVIER_API_KEY` | Elsevier Search API. |
| Web of Science | `WOS_API_KEY` | Starter API, plan gratuito de 50 consultas por día; los resultados se guardan en `cache/bases/`. |
| Web of Science | `WOS_DAILY_LIMIT=50` | Tope local de consultas por día. `.env.example` debe incluir esta línea. |

**Sin claves** la app funciona solo con PubMed: ScienceDirect y Web of Science aparecen como «Sin clave»,
no se consultan y nunca se afirma que se buscó en ellas («Bases consultadas: PubMed»).

`python scripts/probar_bases.py` hace una consulta de prueba y muestra para cada base «OK», «Sin clave» o el
error, y avisa si falta `data/sjr.csv`. En «Detalles técnicos» de la barra lateral se ve el estado de cada
una. No se hace scraping de ninguna página web.

### Seguridad de las claves

**Nunca subas el `.env` a GitHub** (ya está en `.gitignore`) ni pegues una clave en el código. Si
publicas la app en Streamlit Community Cloud, pon las mismas variables en *Settings → Secrets*, con el
formato `GEMINI_API_KEY = "tu_clave"`. Opcional: `NCBI_API_KEY` y `NCBI_EMAIL` permiten más consultas
por segundo a PubMed.

## Ejecutar

```powershell
.venv\Scripts\streamlit run app.py
```

### Precarga de resultados

```powershell
python scripts/precargar_demo.py                       # usa lo ya guardado
python scripts/precargar_demo.py --forzar              # regenera todo
python scripts/regenerar_con_modelo_principal.py       # rehace lo generado con un modelo alternativo
```

El primer script guarda en `cache/` las fichas, los análisis por enfermedad y las fotos del catálogo.
Los resultados se conservan 7 días y se abren al instante; en el catálogo se marcan como «Ficha
disponible». El segundo reemplaza los resultados redactados por un modelo alternativo.

## Pruebas

```powershell
python -m pytest
```

Las pruebas **no usan internet**: un fixture bloquea toda petición HTTP y las respuestas de GBIF,
PubMed y Gemini se simulan. Cubren el formato de compuestos y cursivas, el CSV del catálogo, la
verificación de PMID de la IA y el respaldo entre modelos, la lectura de PubMed, los indicadores y el
sello «Datos limitados», los conectores y criterios de calidad (cuartil, años, duplicados, tope de WoS), la
verificación de la composición por origen, el mapa de hábitat, los niveles de evidencia, el análisis por
enfermedad, los PDF, el almacenamiento local y las tres páginas (catálogo, enfermedades y ficha).
`tests/test_integracion.py` arma una ficha y un análisis por enfermedad completos solo con PubMed, con la
fecha actual simulada, y revisa los mensajes sin evidencia y el contenido del PDF.

## Fuentes de datos

| Dato | Fuente |
|---|---|
| Taxonomía, sinónimos, registros y altitud | [GBIF](https://www.gbif.org) |
| Fotografías (licencia Creative Commons, con autor y licencia a la vista) | [iNaturalist](https://www.inaturalist.org) |
| Compuestos reportados en cada especie | [Wikidata / LOTUS](https://www.wikidata.org) |
| Estructura 2D, propiedades fisicoquímicas | [PubChem](https://pubchem.ncbi.nlm.nih.gov) |
| Evidencia científica | [PubMed (NCBI)](https://pubmed.ncbi.nlm.nih.gov), [ScienceDirect](https://www.sciencedirect.com) y [Web of Science](https://www.webofscience.com), solo papers en inglés |
| Cuartil de las revistas | [SCImago Journal Rank](https://www.scimagojr.com) |
| Límites departamentales | [peru-geojson](https://github.com/juaneladio/peru-geojson) (`data/peru_departamentos.geojson`) |
| Texto completo de papers abiertos | [Europe PMC](https://europepmc.org) |
| Región, origen, enfermedades y usos | `data/plantas_peru.csv` y el libro «Química y medicina nutricional», cap. 13 |

## Limitaciones

- **No es consejo médico.** Es información educativa. No reemplaza la consulta con un profesional.
- Solo se buscan papers en **inglés** en PubMed; la evidencia en español o portugués no se cuenta.
- «Confirmado en papers» significa que el nombre del compuesto aparece en el título o resumen de algún
  paper de esa planta. No prueba que el compuesto cause el efecto.
- LOTUS/Wikidata puede incluir compuestos mal asignados (por ejemplo, fármacos sintéticos). Los
  detectados se marcan como «Posible error de la base de datos» y nunca se eligen como principio activo.
- La composición por lugar de origen se extrae con IA del abstract y, si es de acceso abierto, del texto
  completo (PMC). Cada dato se acepta solo si su frase textual aparece en el paper; lo demás se descarta.
  Los terpenos se identifican por el nombre del compuesto. Casi siempre solo se lee el abstract: lo que
  el artículo informa solo en el texto completo queda como «No reportado en el artículo».
- Los artículos sin PMID (devueltos solo por ScienceDirect o Web of Science) se listan con su DOI, pero la
  IA no extrae de ellos composición ni propiedades.
- Sin `data/sjr.csv` ningún artículo tiene cuartil verificado y los filtros lo excluyen todo: descárgalo con
  `python scripts/descargar_sjr.py`.
- La asociación de plantas con las enfermedades agregadas (columna `enfermedades` del CSV) es una propuesta de
  uso tradicional y debe revisarse; la evidencia mostrada sale siempre de los papers.
- La clasificación por enfermedad usa solo las plantas del catálogo; plantas con pocos papers aparecen
  con baja evidencia o «Datos limitados».
- La búsqueda en PubMed depende del nombre científico y de sus sinónimos; una especie con nombres
  cambiantes puede tener papers que no se encuentren (se pueden agregar nombres en `terminos_pubmed`).
- Los nombres de compuestos en español salen de un diccionario y reglas simples. Los nombres
  sistemáticos largos se dejan en su forma original. Si alguno sale mal, corrígelo en
  `data/nombres_compuestos.csv`.
- La IA puede redactar con imprecisión: por eso cada afirmación cita PMID verificados y puede leerse
  el paper original con un clic.
- Las fichas y los análisis se guardan 7 días en `cache/`. Usa «Actualizar» para volver a consultar.

## Cómo agregar plantas al catálogo

El catálogo es el archivo `data/plantas_peru.csv`: no hay que tocar el código. Ábrelo con un
editor de texto o con Excel (guárdalo como *CSV UTF-8, delimitado por comas*), agrega una fila
y recarga la app. La planta aparece en el catálogo, en el buscador y en la página de
enfermedades.

| Columna | Obligatoria | Qué poner | Ejemplo |
|---|---|---|---|
| `nombre_comun` | sí | Nombre común en el Perú | `Muña` |
| `nombre_cientifico` | sí | Género y especie, sin autor | `Minthostachys mollis` |
| `familia` | sí | Familia botánica | `Lamiaceae` |
| `region_peru` | sí | Región donde crece. El filtro reconoce las palabras *Costa*, *Sierra*, *Selva*, *Cultivada* e *Importada*, y se pueden combinar | `Costa y Selva`, `Sierra (puna)` |
| `origen` | sí | `Nativa` o `Introducida` | `Nativa` |
| `enfermedades` | sí | Claves de enfermedad del libro, separadas por `\|` (tabla de abajo) | `resfrios\|indigestion\|gastritis` |
| `uso_tradicional` | no | Uso popular, en una frase | `Infusión digestiva` |
| `cita_libro` | no | Página o cita del libro. Si se deja vacía, la app muestra «Sin cita registrada» | `Cap. 13, p. <número>` |
| `terminos_pubmed` | no | Otros nombres para buscar en PubMed (sinónimos o nombres mal escritos en los papers), separados por `\|` | `Geranium ayavacense\|pasuchaca` |
| `foto_principal` | no | Número de la foto de iNaturalist que se mostrará primero (ver abajo) | `710229861` |

Reglas:

- Si un texto lleva comas, ponlo entre comillas: `"Infusión digestiva, para cólicos"`.
- Cada especie va una sola vez. Si se repite, la app usa la primera fila y lo avisa en la
  página del catálogo.
- No inventes datos: región, origen y enfermedades deben salir del libro o de una fuente
  confiable. El resto de la ficha (taxonomía, compuestos, papers) lo trae la app de las APIs.

### Elegir la foto principal (`foto_principal`)

1. Busca la especie en [iNaturalist](https://www.inaturalist.org) y abre una foto que muestre la
   planta completa, no solo un acercamiento a la flor.
2. Revisa que tenga licencia Creative Commons (CC BY, CC BY-NC, etc.). La app muestra el autor y
   la licencia debajo de la foto.
3. Copia el número de su dirección: `https://www.inaturalist.org/photos/710229861` →
   `710229861`.

La app busca ese número entre las fotos de la especie: las del taxón, las observaciones del
Perú y las 60 observaciones más votadas del mundo. Si no lo encuentra, usa la foto por defecto
de iNaturalist. Al cambiar la foto de una planta con ficha guardada, vuelve a ejecutar
`scripts/precargar_demo.py --forzar`.

### Citas del libro (`cita_libro`)

Cada planta puede llevar la página o sección del libro «Química y medicina nutricional» donde se
menciona. Escríbela en la columna `cita_libro` del CSV (por ejemplo `Cap. 13, p. <número>`). Aparece
en la pestaña «Propiedades» de la ficha y en la tabla del ranking de cada enfermedad. Si está
vacía, la app muestra «Sin cita registrada». El tema del libro (`13.xx`) ya se cita
solo en la página de enfermedades. Para agregar o corregir un tema, edita
`data/enfermedades_libro.json`.

### Claves de enfermedad

Las claves están en `data/enfermedades_libro.json` (campo `clave`). El código del libro aparece
en la página de enfermedades.

<details>
<summary>Ver las claves de los temas del libro</summary>

| | | |
|---|---|---|
| `acidosis` Acidosis | `acido_urico` Ácido úrico | `alcoholismo` Alcoholismo |
| `alergias` Alergias | `alzheimer` Alzheimer, mal de | `anemia` Anemia |
| `arteriosclerosis` Arteriosclerosis | `artritis` Artritis | `artrosis` Artrosis |
| `asma` Asma | `bronquitis` Bronquitis | `calculos` Cálculos renales y biliares |
| `cancer` Cáncer | `cataratas` Cataratas | `celulitis` Celulitis |
| `cerebro` Cerebro, males del | `ciatica` Ciática | `colesterol` Colesterol |
| `colitis` Colitis ulcerosa | `colon_irritable` Colon irritable | `corazon` Corazón |
| `depresion` Depresión | `diabetes` Diabetes | `diarrea` Diarrea |
| `dientes` Dientes | `envejecimiento` Envejecimiento | `esclerosis_multiple` Esclerosis múltiple |
| `estrenimiento` Estreñimiento | `gastritis` Gastritis | `glaucoma` Glaucoma |
| `hemorroides` Hemorroides | `higado` Hígado, males del (incluye hígado graso) | `hipertension` Hipertensión arterial |
| `impotencia` Impotencia sexual | `indigestion` Indigestión | `infeccion` Infección |
| `inflamacion` Inflamación | `insomnio` Insomnio | `memoria` Memoria |
| `menopausia` Menopausia | `nervios` Nervios | `neumonia` Neumonía |
| `obesidad` Obesidad | `oido` Oído, dolor de | `osteoporosis` Osteoporosis |
| `ovarios` Ovarios | `parkinson` Parkinson, mal de | `piel` Piel, problemas de |
| `prolapso` Prolapso del útero | `prostata` Próstata | `renal` Renal, problemas |
| `retencion_liquidos` Retención de líquidos | `resfrios` Resfríos (gripe) | `sida` SIDA |
| `sinusitis` Sinusitis | `stress` Stress | `tuberculosis` Tuberculosis |
| `ulcera` Úlcera gastrointestinal | `varices` Várices | `vesicula` Vesícula biliar |
| `vista` Vista, males de | `purificacion_sangre` Purificación de la sangre | `ayuno` Ayuno |
| `faringitis` Faringitis y amigdalitis | | |

</details>

Enfermedades agregadas (sin código del libro): `gripe`, `covid19`, `tos`, `soroche`, `reflujo`, `parasitos`,
`calculos_biliares`, `trigliceridos`, `infeccion_urinaria`, `dolor_muscular`, `migrana`, `dolor_menstrual`,
`acne`, `heridas_quemaduras`, `dermatitis`, `hongos_piel` y `ansiedad`. Para agregar otra, copia un tema de
`data/enfermedades_libro.json` y completa `clave`, `nombre`, `sistema`, `consulta_pubmed` (en inglés, con
términos MeSH y `[tiab]`), `terminos_libres` (los mismos términos sin etiquetas, para ScienceDirect y WoS) y
`senales_alarma`; luego agrega la clave en la columna `enfermedades` de las plantas que correspondan.

## Otros archivos de datos que se pueden editar

| Archivo | Para qué sirve |
|---|---|
| `data/nombres_compuestos.csv` | Traducción de nombres de compuestos del inglés al español (`nombre_ingles,nombre_espanol`), p. ej. `pulegone,pulegona`. La app escribe todos los compuestos en español, en minúscula y con letras griegas (α-pineno, β-cariofileno). Si un nombre sale mal traducido, agrégalo aquí. |
| `data/generos_cursiva.txt` | Géneros de bacterias, hongos, parásitos y animales de laboratorio que se escriben en cursiva dentro de los textos (p. ej. *Candida albicans*). Los géneros de las plantas del catálogo ya se reconocen solos. Va un género por línea. |
| `data/farmacos_sinteticos.csv` | Fármacos sintéticos que aparecen por error en bases de datos de productos naturales. La app los marca como «Posible error de la base de datos». |
| `data/enfermedades_libro.json` | Enfermedades (temas del libro y agregadas) con sistema, clave y consultas. |
| `data/sjr.csv` | Lista SJR de SCImago (cuartil por ISSN). |

## Estructura del proyecto

```
app.py              punto de entrada: encabezado, barra lateral y navegación
app_pages/          páginas: ficha, catálogo y enfermedades
fuentes/            clientes de las APIs (GBIF, iNaturalist, Wikidata, PubChem, PubMed, ScienceDirect, Web of Science, SCImago)
ia/                 proveedores de IA (Gemini, OpenAI, SinIA) e instrucciones (prompts)
servicios/          lógica: ficha, análisis por enfermedad, almacenamiento local, catálogo, formato, PDF
ui/                 estilos y componentes visuales
data/               CSV y JSON editables
scripts/            precarga de resultados, regeneración con el modelo principal, pruebas de fuentes y bases, diagnóstico de enfermedades
tests/              pruebas automáticas (pytest, sin internet)
cache/              resultados guardados (se regeneran solos)
salidas/            ejemplos de informes PDF y Markdown
```

*Información educativa. No reemplaza la consulta médica.*
