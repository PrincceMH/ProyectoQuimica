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
  "habitat": "Párrafo sobre hábitat y distribución en el Perú basado en departamentos y altitud de GBIF. Puedes mencionar región natural (costa/sierra/selva) solo si se deduce de los datos.",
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
    {"propiedad": "Antiinflamatoria", "descripcion": "1-2 oraciones con el hallazgo",
     "tipo_estudio": "in vitro | animales | humanos | revisión", "pmids": ["..."],
     "fragmento": "frase TEXTUAL en inglés copiada del abstract del primer PMID citado que respalda la propiedad",
     "fragmento_es": "traducción al español de ese fragmento"}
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
- "resumenes": uno por CADA paper de la lista, en el mismo orden.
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
  "precauciones": [{"texto": "...", "pmids": ["..."]}]
}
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
  "lugar_colecta": {"pais": "", "departamento": "", "localidad": "", "altitud": ""},
  "frase_lugar": "frase TEXTUAL del paper donde se indica el lugar de colecta",
  "parte_planta": "",
  "tipo_muestra": "aceite esencial | extracto etanólico | extracto metanólico | extracto acuoso | otro",
  "metodo_extraccion": "", "rendimiento_pct": null,
  "frase_metodo": "frase TEXTUAL donde se indica el método de extracción",
  "tecnica_analitica": "", "equipo": "marca y modelo si se menciona",
  "frase_equipo": "frase TEXTUAL donde se indica la técnica o el equipo",
  "compuestos": [{"nombre": "nombre en inglés tal como aparece en el paper", "porcentaje": 0.0,
                  "frase": "frase TEXTUAL del paper que contiene el nombre y el número"}]
}]}
REGLAS ADICIONALES:
- Una entrada por muestra distinta (otro lugar, parte de la planta o tipo de extracto).
- Solo compuestos mayoritarios con su porcentaje explícito (máximo 6 por muestra).
- Las frases deben copiarse EXACTAMENTE del texto entregado, sin traducir ni resumir.
- Si un dato no aparece en el texto, deja "" o null. No lo deduzcas ni lo inventes.
- Si el paper no reporta composición química por muestra, no devuelvas ninguna entrada para él.
"""
