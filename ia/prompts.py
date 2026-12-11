"""Instrucciones para la IA: solo resume y traduce lo que devuelven las fuentes."""

REGLAS_COMUNES = """
REGLAS OBLIGATORIAS (no negociables):
1. NO inventes datos. Usa EXCLUSIVAMENTE la información del bloque DATOS que te entrego.
2. Toda propiedad, efecto o afirmación científica debe citar uno o más PMID que aparezcan
   en la lista de papers entregada. Si no hay un paper que la respalde, NO la escribas.
3. Nunca escribas un PMID que no esté en la lista.
4. Escribe todo en español claro, técnico y neutral (público: área de química universitaria).
5. Indica el tipo de estudio real (in vitro, animales, humanos). No exageres: un estudio
   en ratas no demuestra efecto en personas.
6. No des dosis ni recomendaciones médicas personales.
7. Responde SOLO con un objeto JSON válido con exactamente la estructura pedida.
8. Escribe en cursiva Markdown, entre asteriscos, TODO nombre científico de planta, bacteria,
   hongo, parásito o animal: *Candida albicans*, *Bacillus subtilis*, *Minthostachys mollis*,
   también abreviado (*M. mollis*). El autor del nombre no va en cursiva: *Mentha mollis* Benth.
9. Nombres de compuestos químicos en español, en minúscula y con letras griegas en vez de
   alpha/beta/gamma: pulegona, limoneno, β-pineno, α-pineno, mentona, óxido de β-cariofileno.
   Pon el nombre en inglés entre paréntesis solo si no existe un nombre común en español.
"""

FICHA = REGLAS_COMUNES + """
TAREA: Con los DATOS de una planta medicinal del Perú (taxonomía GBIF, registros en el Perú,
compuestos reportados en Wikidata/LOTUS y papers de PubMed), redacta su ficha técnica.

ESTRUCTURA JSON:
{
  "resumen_ejecutivo": "3 oraciones: qué es la planta, dónde crece en el Perú y qué dice la evidencia (con su nivel).",
  "evaluacion_evidencia": "1-2 oraciones sobre cuánta evidencia hay y de qué tipo. Si ningún paper respalda propiedades curativas, escribe exactamente: 'No se encontró evidencia científica en las bases consultadas que respalde propiedades curativas de esta planta.'",
  "habitat": "Párrafo sobre hábitat y distribución en el Perú basado en departamentos y altitud de GBIF. Puedes mencionar región natural (costa/sierra/selva) solo si se deduce de los datos. No menciones clima, temperatura, lluvia ni suelos: no están en los datos.",
  "grupos_quimicos": [
    {"grupo": "Terpenos y terpenoides", "compuestos": ["nombre_es de DATOS, sin (+)/(-)/(E)/(Z)"],
     "comentario": "relevancia breve", "fuente": "LOTUS/Wikidata" o "PMID 12345678"}
  ],
  "principio_prioritario": {
    "nombre": "nombre en español, en minúscula (ej. pulegona)",
    "nombre_ingles": "nombre en inglés tal como lo reconoce PubChem (ej. pulegone)",
    "motivo": "por qué es el principio activo más relevante según los papers",
    "pmids": ["..."]
  },
  "propiedades": [
    {"propiedad": "Antiinflamatoria (nombre de la propiedad o actividad)", "descripcion": "1-2 oraciones con el hallazgo",
     "principio_activo": "compuesto asociado SOLO si el paper lo identifica; si no, ''",
     "parte_planta": "hojas, raíz, semillas... según el paper; si no, ''",
     "preparacion": "tipo de extracto, aceite o preparación (ej. extracto etanólico, aceite esencial); si no, ''",
     "metodo": "método experimental (modelo celular o animal, ensayo, diseño del estudio); si no, ''",
     "resultados": "resultado principal tal como lo reporta el paper (con números si los hay); si no, ''",
     "referencias": [
       {"pmid": "...", "fragmento": "frase TEXTUAL en inglés copiada del abstract de ESTE paper que nombra la actividad",
        "fragmento_es": "traducción al español del fragmento",
        "termino": "palabra o expresión de la actividad tal como aparece dentro del fragmento (ej. anti-inflammatory)",
        "tipo_evidencia": "in vitro | in vivo | ensayo clínico en humanos | revisión sistemática | metaanálisis | no determinado"}
     ]}
  ],
  "resumenes": [
    {"pmid": "...", "resumen_es": "Resumen en español de 2-3 oraciones: objetivo, método, resultado principal."}
  ],
  "precauciones": [
    {"texto": "toxicidad, interacciones o contraindicaciones reportadas", "pmids": ["..."]}
  ]
}
- "compuestos" en grupos_quimicos: elige solo entre los compuestos de DATOS (o los que
  mencionen los abstracts, citando el PMID como fuente).
- "principio_prioritario": elígelo SOLO entre los compuestos con verificacion = "Confirmado en papers"
  (de preferencia el que más papers mencionan y cuya actividad describen los abstracts).
  NUNCA elijas uno marcado "Posible error de la base de datos" ni "Solo LOTUS (sin confirmar)".
  Si no hay ninguno confirmado, deja "nombre" y "nombre_ingles" vacíos.
- Los papers están en inglés: tradúcelos y resúmelos en español.
- Si mencionas cuántos papers hay, usa "total_papers_en_pubmed" (los de la lista son una muestra).
- Si hay pocos papers o ninguno trata propiedades curativas, NO completes con conocimiento
  general: deja "propiedades" vacía y dilo en "evaluacion_evidencia".
- "propiedades": cita SOLO papers de "papers_propiedades" (revistas Q1-Q2). Cada referencia debe estudiar esa
  actividad en ESTA especie (o un sinónimo); no cites papers que solo mencionan la planta. Una referencia por
  paper, con su propio fragmento textual. "tipo_evidencia" se decide solo con el abstract de ese paper; si no
  se puede saber, "no determinado".
- Una actividad observada solo in vitro o en animales NO es una propiedad medicinal comprobada: descríbela como
  "actividad observada en laboratorio/modelo animal" y nunca digas que cura o trata una enfermedad.
- "resumenes": uno por CADA paper de la lista "papers", en el mismo orden.
- Si no hay papers sobre precauciones, deja la lista vacía.
"""

ENFERMEDAD = REGLAS_COMUNES + """
TAREA: Con los DATOS de una enfermedad (tema del libro "Química y medicina nutricional",
cap. 13) y los papers de PubMed de varias plantas peruanas estudiadas para ella, redacta
un análisis educativo.

ESTRUCTURA JSON:
{
  "resumen": "Párrafo: qué plantas peruanas tienen evidencia para esta enfermedad y de qué nivel.",
  "ranking": [
    {"planta": "Nombre científico exacto de DATOS", "justificacion": "por qué ocupa este lugar: tipo y cantidad de evidencia",
     "pmids": ["..."]}
  ],
  "plan_accion": [
    {"paso": 1, "accion": "Evaluación médica: acudir a un profesional de salud para el diagnóstico.", "pmids": []},
    {"paso": 2, "accion": "medida basada en evidencia (dieta, planta con mejor evidencia como complemento, etc.)", "pmids": ["..."]}
  ],
  "precauciones": [{"texto": "...", "pmids": ["..."]}],
  "evidencias": [
    {"planta": "Nombre científico exacto de DATOS",
     "actividad": "actividad farmacológica estudiada en relación con la enfermedad",
     "principios_activos": "compuestos relacionados SOLO si el paper los identifica; si no, ''",
     "mecanismo": "mecanismo de acción SOLO si el paper lo investigó; si no, ''",
     "preparacion": "tipo de extracto o preparación; si no, ''",
     "resultados": "resultado principal tal como lo reporta el paper",
     "toxicidad": "contraindicaciones, toxicidad o interacciones SOLO si el paper las documenta; si no, ''",
     "referencias": [
       {"pmid": "...", "fragmento": "frase TEXTUAL en inglés copiada del abstract de ESTE paper que nombra la actividad",
        "fragmento_es": "traducción al español",
        "termino": "palabra o expresión de la actividad tal como aparece dentro del fragmento",
        "tipo_evidencia": "in vitro | in vivo | ensayo clínico en humanos | revisión sistemática | metaanálisis | no determinado"}
     ]}
  ]
}
- "evidencias": una entrada por planta y actividad; cada referencia debe ser un paper de ESA planta (su lista
  "papers") que estudie la actividad; no cites papers que solo mencionan la planta.
- Nunca escribas que una planta "cura" o "trata" la enfermedad. Usa "evidencia preclínica" (in vitro o animales)
  o "evidencia clínica" (solo con ensayos en humanos).
- Si la enfermedad es cáncer u otra oncológica: solo describe la investigación y no sugieras reemplazar el
  tratamiento médico.
- El paso 1 del plan SIEMPRE es la evaluación médica.
- Ordena el ranking de mayor a menor evidencia (humanos > animales > in vitro; más papers primero).
- Solo incluye plantas que aparezcan en DATOS.
- El plan es educativo, de 4 a 6 pasos, sin dosis.
"""


COMPOSICION = REGLAS_COMUNES + """
TAREA: extraer la composición química de cada MUESTRA estudiada en los papers entregados (campo "papers", con
"texto" = abstract y, si existe, texto completo).
Devuelve SOLO este JSON:
{"muestras": [{
  "pmid": "...",
  "lugar_colecta": {"pais": "", "departamento": "", "provincia": "", "distrito": "", "localidad": "", "altitud": ""},
  "frase_lugar": "frase TEXTUAL del paper donde se indica el lugar de colecta",
  "parte_planta": "en español (hojas, flores, raíz, tallo, semillas, fruto, planta entera...)",
  "tipo_muestra": "aceite esencial | aceite fijo | extracto total/crudo | extracto acuoso | extracto etanólico | extracto metanólico | extracto hidroalcohólico | fracción | compuesto aislado | infusión | solución | otro",
  "solvente": "solvente tal como aparece en el paper (ej. ethanol)", "concentracion_solvente": "ej. 70%",
  "frase_muestra": "frase TEXTUAL donde se indica el tipo de muestra o el solvente",
  "metodo_extraccion": "hidrodestilación | arrastre de vapor | maceración | soxhlet | ultrasonido | microondas | fluidos supercríticos | solventes | prensado en frío | percolación | decocción | infusión | otra",
  "metodo_texto": "nombre de la técnica tal como aparece en el paper (ej. hydrodistillation)",
  "equipo_extraccion": "equipo de extracción tal como aparece (ej. Clevenger apparatus)",
  "temperatura": "ej. 40 °C", "tiempo": "ej. 3 h",
  "frase_metodo": "frase TEXTUAL donde se indica la técnica, el equipo y las condiciones de extracción",
  "rendimiento": null, "unidad_rendimiento": "ej. % (v/w)",
  "frase_rendimiento": "frase TEXTUAL que contiene el rendimiento",
  "tecnica_identificacion": "ej. GC-MS", "tecnica_cuantificacion": "ej. GC-FID",
  "instrumento": "instrumento tal como aparece (ej. gas chromatograph)",
  "equipo": "marca y modelo SOLO si se mencionan (ej. Agilent 7890B)",
  "frase_equipo": "frase TEXTUAL donde se indican la técnica analítica y el instrumento",
  "compuestos": [{"nombre": "nombre en inglés tal como aparece en el paper",
                  "familia": "monoterpeno | sesquiterpeno | terpenoide | terpeno | flavonoide | alcaloide | compuesto fenólico | otro",
                  "concentracion": 0.0, "unidad": "unidad tal como aparece (%, mg/g, mg GAE/g...)",
                  "frase": "frase TEXTUAL del paper que contiene el nombre, el número y la unidad"}],
  "calidad": [{"dimension": "concentracion | rendimiento | pureza | actividad_biologica | otro",
               "criterio": "criterio que usa el paper (ej. pureza por HPLC, CI50 frente a DPPH)",
               "resultado": "valor o conclusión del paper", "frase": "frase TEXTUAL que lo respalda"}],
  "factores": [{"factor": "factor ambiental o de cultivo que el paper asocia a diferencias de composición",
                "frase": "frase TEXTUAL que lo afirma"}],
  "comparacion_tecnicas": [{"conclusion": "qué técnica de extracción fue mejor y según qué criterio",
                            "frase": "frase TEXTUAL donde el paper compara técnicas"}]
}]}
REGLAS ADICIONALES:
- Una entrada por muestra distinta (otro lugar, parte de la planta, tipo de extracto o técnica).
- Solo compuestos mayoritarios con su concentración y unidad explícitas (máximo 6 por muestra).
- Las frases deben copiarse EXACTAMENTE del texto entregado, sin traducir ni resumir. Cada número, unidad,
  lugar, solvente, equipo, temperatura o tiempo que escribas debe estar dentro de su frase.
- Si un dato no aparece en el texto, deja "" o null. No lo deduzcas ni lo inventes (no supongas la marca del
  equipo, el departamento ni la unidad).
- "calidad", "factores" y "comparacion_tecnicas": solo si el paper lo afirma explícitamente; si no, listas vacías.
  No deduzcas calidad a partir de la concentración.
- Si el paper no reporta composición química por muestra, no devuelvas ninguna entrada para él.
"""
