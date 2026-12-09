"""Redacta un post concreto del plan con Claude (salida estructurada vía herramienta forzada)."""
import os

from agent import state as st

FORMATS = {
    "text": "Solo texto, sin imagen. Ideal para opinión, reflexión o historia corta.",
    "insight": "Imagen con una idea fuerte (titular + frase de apoyo).",
    "question": "Imagen con una pregunta que interpela al lector.",
    "compare": "Imagen antes/después: cómo se trabaja hoy vs. con el proceso bien hecho.",
    "steps": "Imagen con 3-5 pasos de un proceso o método.",
    "carousel": "Carrusel: portada + 4-6 slides + cierre. Para guías, listas y señales.",
    "stat": "Imagen con una cifra. SOLO si la cifra está en facts.",
    "checklist": "Imagen con una lista de comprobación (4-5 puntos) que el lector puede aplicar a su empresa.",
    "myth": "Imagen mito vs realidad (2-3 pares) para desmontar creencias habituales.",
    "code": "Imagen con un fragmento corto de código (Deluge, fórmula, API) y qué resuelve. Para posts técnicos.",
    "event": "Imagen de anuncio de evento o webinar. SOLO si el evento aparece en el contexto del equipo.",
    "case": "Imagen de caso de éxito: cliente, reto, solución y resultado. SOLO clientes y resultados del brief o facts.",
}

VISUAL_SCHEMA = {
    "type": "object",
    "description": "Texto de la imagen. Vacío si format=text.",
    "properties": {
        "headline": {"type": "string", "description": "Máx. 70 caracteres"},
        "body": {"type": "string", "description": "Máx. 140 caracteres"},
        "steps": {"type": "array", "items": {"type": "string"}, "description": "steps: 3-5, máx. 60 car."},
        "before": {"type": "array", "items": {"type": "string"}, "description": "compare: 3 puntos, máx. 45 car."},
        "after": {"type": "array", "items": {"type": "string"}, "description": "compare: 3 puntos, máx. 45 car."},
        "stat": {"type": "object", "properties": {"value": {"type": "string"}, "label": {"type": "string"},
                                                  "source": {"type": "string"}}},
        "slides": {"type": "array", "description": "carousel: 4-6", "items": {"type": "object", "properties": {
            "title": {"type": "string"}, "body": {"type": "string"}}, "required": ["title", "body"]}},
        "cta": {"type": "string", "description": "carousel: cierre, máx. 60 car."},
        "items": {"type": "array", "items": {"type": "string"}, "description": "checklist: 4-5 puntos, máx. 55 car."},
        "pairs": {"type": "array", "description": "myth: 2-3 pares", "items": {"type": "object", "properties": {
            "myth": {"type": "string", "description": "máx. 60 car."}, "reality": {"type": "string", "description": "máx. 70 car."}},
            "required": ["myth", "reality"]}},
        "code": {"type": "string", "description": "code: 4-10 líneas, sencillo y correcto; sin datos reales ni claves"},
        "language": {"type": "string", "description": "code: Deluge, Python, JSON..."},
        "event": {"type": "object", "description": "event", "properties": {
            "day": {"type": "string", "description": "Día, p. ej. 12"}, "month": {"type": "string", "description": "Mes corto, p. ej. dic"},
            "details": {"type": "string", "description": "Hora · formato/lugar, máx. 60 car."},
            "cta": {"type": "string", "description": "p. ej. Inscríbete gratis"}}},
        "case": {"type": "object", "description": "case", "properties": {
            "client": {"type": "string"}, "challenge": {"type": "string", "description": "máx. 80 car."},
            "solution": {"type": "string", "description": "máx. 80 car."},
            "result": {"type": "string", "description": "máx. 80 car.; solo resultados del brief o facts, sin inventar cifras"}}},
    },
}

POST_SCHEMA = {
    "type": "object",
    "properties": {
        "copy": {"type": "object", "properties": {
            "linkedinpage": {"type": "string", "description": "600-1300 caracteres"},
            "twitter": {"type": "string", "description": "Máx. 250 caracteres incluido el enlace"},
            "facebookpage": {"type": "string", "description": "300-700 caracteres"},
            "linkedinprofile": {"type": "string",
                                "description": "Versión para el LinkedIn personal del CEO: 700-1300 caracteres, primera persona"}},
            "required": ["linkedinpage", "twitter", "facebookpage"]},
        "visual": VISUAL_SCHEMA,
        "alt_text": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "string"},
                    "description": "Ids de los documentos de la biblioteca usados (vacío si ninguno)"},
    },
    "required": ["copy", "visual", "alt_text"],
}

CEO_RULES = """
Versión del CEO (linkedinprofile): no es el mismo texto en primera persona; es su opinión o aprendizaje
sobre el tema, con su voz. NUNCA inventes anécdotas, clientes, conversaciones ni experiencias concretas
suyas: habla de patrones ("en muchas empresas veo...") y deja que él añada su historia al revisar.
Menos enlaces y hashtags que la página (máx. 1 enlace al final, 0-2 hashtags).
"""

RULES = """
Reglas de redacción:
- Español de España, tuteo. Primera línea = gancho concreto (un problema, una tensión, una pregunta real).
- Una sola idea por post. Aporta algo útil aunque el lector nunca contrate: un criterio, un paso, un error a evitar.
- Nombra herramientas y procesos concretos (Zoho CRM, Creator, Flow, Desk, Analytics, Projects, Deluge, Blueprints, Zia, MCP...).
- Prohibido: "en el mundo actual", "revolucionar", "sinergia", "game changer", "desbloquear el potencial", promesas vagas.
- Máximo 1 emoji por post (o ninguno). Hashtags: 2-3 en LinkedIn, 1-2 en X, 0-2 en Facebook, al final.
- La llamada a la acción depende de la etapa del embudo:
  · autoridad: invita a comentar o enlaza la página del servicio; nada de venta.
  · prueba: enlaza la página del servicio o del caso; deja claro qué problema se resolvió.
  · conversion: invita a una de las ofertas activas de la lista "offers" (preferiblemente las de etapa conversión),
    con un motivo concreto para hacerlo ahora. Usa la URL exacta que figura en la oferta, sin modificarla.
  En X el enlace cuenta dentro de los 250 caracteres.
- Si el brief cita una fuente (noticia, novedad de Zoho), menciónala de forma natural y enlázala en LinkedIn;
  no añadas datos de la noticia que no estén en el brief.
- Nunca inventes eventos, webinars, lanzamientos, fechas u horas: solo los que aparezcan en el contexto del equipo.
  Si el brief menciona uno que no está en el contexto, no lo uses y escribe el post sin él.
- Nunca inventes ofertas, descuentos, plazos ni recursos descargables que no estén en "offers".
- NUNCA inventes cifras, porcentajes, clientes ni resultados. Solo datos de "facts". Los casos de éxito se
  describen únicamente con lo que dice su ángulo.
- El texto de la imagen no repite el copy: lo resume o lo estructura. Frases cortas, sin hashtags.

Cómo debe sonar (lo más importante: que parezca escrito por una persona en LinkedIn, no por una IA):
- Escribe como hablarías a un cliente de confianza tomando un café. Si una frase no la dirías en voz alta, reescríbela.
- Nada de aclaraciones entre paréntesis: «todo en un mismo sitio (Zoho)» → «todo en Zoho», «Fertilitas (salud y
  fertilidad)» → «Fertilitas, una clínica de fertilidad» o simplemente «Fertilitas». Si algo necesita explicación,
  va en la frase, no entre paréntesis.
- Frases normales, con verbos. Varía la longitud: alguna muy corta, otras más largas. No todo en frases sueltas de
  una línea ni todo en listas.
- Evita las muletillas típicas de IA: «No es X, es Y», «¿El resultado?», «Spoiler:», «Aquí va la clave:»,
  «Seamos sinceros», «En definitiva», tríos de adjetivos, dos puntos cada dos frases, rayas (—) y frases que
  empiezan con «Y es que».
- Vocabulario de calle, no de folleto: «perder horas copiando datos» mejor que «ineficiencias operativas»;
  «que se haga solo» mejor que «automatización de procesos end-to-end».
- Nada de traducciones del inglés: «hacer sentido», «aplicar a», «en el día de hoy», «a nivel de».
- Las palabras técnicas, solo si aportan y explicadas con un ejemplo, no con una definición.
"""


def brand_context(cfg: dict) -> str:
    b = cfg["brand"]
    pillars = "\n".join(
        f"- {p['name']} ({p['url']}):\n    " + "\n    ".join(f"· {a}" for a in p["angles"])
        for p in cfg["pillars"])
    facts = "\n".join(f"- {f}" for f in st.load_facts(cfg)) or "- (ninguno)"
    sg = cfg.get("strategy", {})
    offers = "\n".join(
        f"- {o['name']}" + (f" ({o['url']})" if o.get("url") else "") + f" → etapa: {o.get('stage', 'cualquiera')}"
        + (f"; cuándo usarla: {o['notes']}" if o.get("notes") else "")
        for o in st.load_offers(cfg) if o.get("active", True) and o.get("name")) or "- (ninguna)"
    return (f"Empresa: {b['name']} ({b['website']}), consultora tecnológica partner de Zoho.\n"
            f"Audiencia: {b['audience']}\nTono: {b['tone']}\n\n"
            f"Objetivo de marketing: {sg.get('objective', '')}\nCliente ideal: {sg.get('ideal_customer', '')}\n"
            f"Ofertas permitidas (offers):\n{offers}\n\n"
            f"Pilares y ángulos (lo que vendemos):\n{pillars}\n\nfacts (únicas cifras permitidas):\n{facts}\n")


REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "scores": {"type": "object", "description": "1 (muy flojo) a 5 (excelente)", "properties": {
            "gancho": {"type": "integer"}, "utilidad": {"type": "integer"}, "especificidad": {"type": "integer"},
            "voz": {"type": "integer"}, "naturalidad": {"type": "integer"}, "cta": {"type": "integer"},
            "veracidad": {"type": "integer"}},
            "required": ["gancho", "utilidad", "especificidad", "voz", "naturalidad", "cta", "veracidad"]},
        "problems": {"type": "array", "items": {"type": "string"},
                     "description": "Problemas concretos y cómo arreglarlos (cita la frase)"},
        "verdict": {"type": "string", "enum": ["ok", "rewrite"]},
        "note": {"type": "string", "description": "Una frase para el equipo: por qué este post funciona o qué vigilar"},
    },
    "required": ["scores", "problems", "verdict", "note"],
}

EDITOR_SYSTEM = """Eres el editor jefe de marketing de una consultora B2B. Revisas un post antes de que lo vea el CEO.
Eres exigente: un post mediocre es peor que no publicar. Evalúa con criterio de alguien que quiere generar clientes:
- gancho: ¿la primera línea haría parar a un director de operaciones que está haciendo scroll?
- utilidad: ¿el lector se lleva algo aplicable aunque nunca contrate?
- especificidad: ¿hay ejemplos, herramientas, procesos concretos, o son generalidades intercambiables?
- voz: ¿suena a persona experta, sin clichés de IA ni tono corporativo? ¿La versión del CEO suena a él?
- naturalidad: ¿se lee como un post normal de LinkedIn escrito por una persona? Penaliza aclaraciones entre
  paréntesis, frases forzadas o que nadie diría en voz alta, muletillas de IA («No es X, es Y», «¿El resultado?»,
  rayas, dos puntos constantes), tecnicismos innecesarios y traducciones del inglés. Cita la frase y propón cómo
  lo diría una persona.
- cta: ¿la llamada a la acción encaja con la etapa del embudo y no es forzada?
- veracidad: ¿hay cifras, clientes, anécdotas, eventos/webinars o datos de actualidad que no estén en el contexto del
  equipo, facts, documentos PÚBLICOS de la biblioteca o fuentes citadas? ¿Revela algo de un documento INTERNO?
  (en cualquiera de los dos casos: 1)
verdict = "rewrite" si alguna nota es menor que 4 o hay cualquier dato inventado."""


def _brief(cfg: dict, item: dict) -> str:
    fmt = item["format"]
    user = (f"Fecha: {item['date']}\nPilar: {item['pillar']}\nCampaña: {item.get('campaign') or '-'}\n"
            f"Tema: {item['topic']}\nBrief del director editorial: {item.get('angle', '')}\n"
            f"Por qué este post: {item.get('rationale', '')}\n"
            f"Etapa del embudo: {item.get('funnel_stage', 'autoridad')}\nLlamada a la acción prevista: {item.get('cta', '')}\n"
            f"Formato: {fmt} — {FORMATS[fmt]}\n")
    if fmt == "carousel" and "twitter" in cfg.get("channels", []):
        user += ("\nEn X este carrusel irá como una sola imagen resumen con los títulos de las slides: el texto de X "
                 "debe invitar a ver el carrusel completo en LinkedIn.\n")
    own = item.get("own") or {}
    if own.get("path"):
        user += ("\nEste post lleva una imagen propia del equipo (p. ej. una captura de pantalla)"
                 + (f": {own['description']}" if own.get("description") else "")
                 + ". El texto debe encajar con ella y puede referirse a lo que se ve; no describas detalles que no te han contado.\n")
    ctx = st.context_for_date(item["date"])
    if ctx:
        user += ("\nContexto del equipo para estas fechas (úsalo si es relevante para este post; "
                 "no metas todo en todos los posts):\n" + ctx)
    refs = st.load_context("ejemplos")
    if refs.strip():
        user += "\nReferencias de estilo que le gustan al equipo (inspírate en el nivel y el tono; no copies):\n" + refs
    return user


def generate_post(cfg: dict, item: dict, feedback: str | None = None) -> dict:
    if os.getenv("MOCK"):
        from agent.mock import mock_post
        return mock_post(item)
    from agent.llm import call_tool

    fmt = item["format"]
    user = "Redacta este post del plan.\n" + _brief(cfg, item)
    if feedback and item.get("post"):
        user += (f"\nVersión anterior:\n{item['post']}\n\nCambios pedidos: {feedback}\n"
                 "Mantén lo que no se pide cambiar.")
    user += ("\n\nAntes de escribir, piensa: ¿qué situación concreta vive el lector?, ¿qué idea única se lleva?, "
             "¿qué gancho la abre mejor? Prueba mentalmente 3 ganchos distintos y quédate con el más concreto.")
    ceo = cfg.get("ceo", {})
    # Solo se redactan textos para las redes que se publican (config.yaml → channels + CEO)
    all_copy = POST_SCHEMA["properties"]["copy"]["properties"]
    nets = [n for n in cfg["channels"] if n in all_copy] + (["linkedinprofile"] if ceo.get("enabled") else [])
    schema = {**POST_SCHEMA, "properties": {**POST_SCHEMA["properties"], "copy": {
        "type": "object", "properties": {n: all_copy[n] for n in nets}, "required": nets}}}
    system_extra = ""
    if ceo.get("enabled"):
        system_extra = (f"\nCEO: {ceo.get('name') or '(sin nombre)'}, {ceo.get('role', '')}. "
                        f"Voz del CEO: {ceo.get('voice', '')}\n" + CEO_RULES)
    system = (cfg.get("strategy", {}).get("role", "Eres el equipo de contenido de la empresa.") + "\n"
              "Ahora redactas un post concreto que ya está aprobado en el plan.\n" + brand_context(cfg) + RULES + system_extra)
    from agent import library
    cat = library.catalog()
    if cat:
        system += "\n" + library.LIBRARY_RULES + "Índice:\n" + cat
    helpers = library.helpers()
    tool = {"name": "submit_post", "description": "Entrega el post terminado.", "input_schema": schema}
    post = call_tool(cfg, "content", system, user, tool, helpers)

    # Revisión del editor jefe: si no pasa el listón, una reescritura con sus notas
    if cfg.get("quality", {}).get("editor_review", True):
        review = review_post(cfg, item, post)
        if review["verdict"] == "rewrite" and review["problems"]:
            fix = (user + f"\n\nBorrador anterior:\n{post}\n\nEl editor jefe lo ha devuelto con estas notas:\n- "
                   + "\n- ".join(review["problems"]) + "\nReescríbelo resolviendo todas.")
            post = call_tool(cfg, "content", system, fix, tool, helpers)
            review = review_post(cfg, item, post)
        post["review"] = review

    stat = post["visual"].get("stat") or {}
    if fmt == "stat" and stat.get("value", "") not in " ".join(st.load_facts(cfg)):
        item["format"] = "insight"  # red de seguridad contra cifras inventadas
        post["visual"].pop("stat", None)
    return post


def review_post(cfg: dict, item: dict, post: dict) -> dict:
    from agent.llm import call_tool

    facts = "\n".join(f"- {f}" for f in st.load_facts(cfg)) or "- (ninguno)"
    from agent import library
    used = post.get("sources") or []
    lib = library.read_for_agent({"ids": used}) if used else "(no ha usado documentos de la biblioteca)"
    user = (f"Brief del post:\n{_brief(cfg, item)}\nfacts permitidos:\n{facts}\n\n"
            f"Documentos de la biblioteca que dice haber usado (los PÚBLICOS se pueden citar; de los INTERNOS no puede "
            f"aparecer cliente, cifra ni detalle identificable):\n{lib}\n\n"
            f"Post a revisar:\n{ {k: v for k, v in post.items() if k != 'review'} }")
    tool = {"name": "submit_review", "description": "Entrega la revisión.", "input_schema": REVIEW_SCHEMA}
    return call_tool(cfg, "editor", EDITOR_SYSTEM + "\n\n" + brand_context(cfg), user, tool)