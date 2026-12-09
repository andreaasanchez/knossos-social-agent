"""Agente 1 · Director editorial.

Prepara la línea editorial de cada mes (objetivo, campañas, foco semanal y calendario de posts) y
conversa con el CEO para ajustarla. No escribe los posts: eso lo hace el agente de contenido
(agent/content.py) a partir de los huecos aprobados aquí.
"""
import calendar
import json
import os
from datetime import date, datetime, timedelta

from agent import library
from agent import state as st
from agent.content import FORMATS, brand_context

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]

SLOT_PROPS = {
    "date": {"type": "string", "description": "AAAA-MM-DD"},
    "time": {"type": "string", "description": "HH:MM, hora de Madrid"},
    "pillar": {"type": "string"},
    "campaign": {"type": "string", "description": "Campaña a la que pertenece, si alguna"},
    "topic": {"type": "string", "description": "Tema concreto en una frase"},
    "angle": {"type": "string", "description": "Brief para el redactor: qué debe entender o sentir el lector"},
    "format": {"type": "string", "enum": list(FORMATS)},
    "funnel_stage": {"type": "string", "enum": ["autoridad", "prueba", "conversion"]},
    "cta": {"type": "string", "description": "Qué se pide al lector al final y con qué enlace u oferta"},
    "ceo": {"type": "boolean", "description": "Si también sale en el LinkedIn personal del CEO"},
    "rationale": {"type": "string", "description": "Por qué este post, en esta fecha, sirve al objetivo del mes"},
}
SLOT_REQ = ["date", "time", "pillar", "topic", "angle", "format", "funnel_stage", "cta"]

TOOLS = [
    {"name": "propose_editorial", "description": "Crea o sustituye la línea editorial completa del mes.",
     "input_schema": {"type": "object", "properties": {
         "strategy": {"type": "object", "description": "El razonamiento estratégico del mes, ANTES del calendario", "properties": {
             "diagnosis": {"type": "string", "description": "Punto de partida: qué se ha publicado, qué falta, qué pide el contexto del equipo"},
             "goal": {"type": "string", "description": "Objetivo del mes, concreto y medible (p. ej. nº de llamadas o conversaciones)"},
             "audience_insight": {"type": "string", "description": "Qué le preocupa este mes al cliente ideal y por qué ahora"},
             "key_messages": {"type": "array", "items": {"type": "string"}, "description": "2-3 mensajes que todo el mes refuerza"},
             "narrative": {"type": "string", "description": "Arco del mes semana a semana: de qué a qué llevamos al lector"},
             "research": {"type": "string", "description": "Qué novedades o fuentes se usan y por qué (o 'ninguna')"},
             "self_review": {"type": "string", "description": "Autocrítica: puntos débiles del plan y cómo se han corregido"}},
             "required": ["diagnosis", "goal", "audience_insight", "key_messages", "narrative", "self_review"]},
         "summary": {"type": "string", "description": "Línea editorial del mes en 3-5 frases: objetivo, mensaje principal, qué se empuja"},
         "campaigns": {"type": "array", "items": {"type": "object", "properties": {
             "name": {"type": "string"}, "goal": {"type": "string"}, "service": {"type": "string"},
             "dates": {"type": "string"}}, "required": ["name", "goal"]}},
         "weeks": {"type": "array", "items": {"type": "object", "properties": {
             "week": {"type": "string", "description": "AAAA-Www"}, "focus": {"type": "string"}},
             "required": ["week", "focus"]}},
         "slots": {"type": "array", "items": {"type": "object", "properties": SLOT_PROPS, "required": SLOT_REQ}}},
         "required": ["strategy", "summary", "weeks", "slots"]}},
    {"name": "propose_week", "description": "Crea o sustituye la planificación de UNA semana del mes, sin tocar el resto.",
     "input_schema": {"type": "object", "properties": {
         "week": {"type": "string", "description": "AAAA-Www"},
         "focus": {"type": "string", "description": "Foco de la semana"},
         "summary": {"type": "string", "description": "Solo si el mes aún no tiene resumen: 2-3 frases"},
         "slots": {"type": "array", "items": {"type": "object", "properties": SLOT_PROPS, "required": SLOT_REQ}}},
         "required": ["week", "focus", "slots"]}},
    {"name": "update_slot", "description": "Cambia campos de un post del calendario.",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"},
                                                       "fields": {"type": "object", "properties": SLOT_PROPS}},
                      "required": ["id", "fields"]}},
    {"name": "add_slot", "description": "Añade un post al calendario.",
     "input_schema": {"type": "object", "properties": SLOT_PROPS, "required": SLOT_REQ}},
    {"name": "remove_slot", "description": "Quita un post del calendario.",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    library.READ_TOOL,
    {"name": "revise_post", "description": "Pide al agente de contenido que reescriba un post YA CREADO.",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"},
                                                       "instructions": {"type": "string"}},
                      "required": ["id", "instructions"]}},
]


def web_tools(cfg: dict) -> list[dict]:
    """Búsqueda web de Anthropic (la ejecuta la API; no hay que programar nada más)."""
    edc = cfg.get("editorial", {})
    if not edc.get("web_search", True) or os.getenv("MOCK"):
        return []
    tool = {"type": "web_search_20250305", "name": "web_search", "max_uses": edc.get("max_searches", 6),
            "user_location": {"type": "approximate", "country": "ES", "timezone": "Europe/Madrid"}}
    if edc.get("blocked_domains"):
        tool["blocked_domains"] = edc["blocked_domains"]
    return [tool]


def _weeks_of(month: str) -> list[str]:
    y, m = map(int, month.split("-"))
    out, d = [], date(y, m, 1)
    while d.month == m:
        if st.week_of(d.isoformat()) not in out:
            out.append(st.week_of(d.isoformat()))
        d += timedelta(days=1)
    return out


def month_label(month: str) -> str:
    y, m = month.split("-")
    return f"{MESES[int(m) - 1]} {y}"


def available_slots(month: str, cfg: dict) -> list[str]:
    """Huecos de publicación del mes según config (desde mañana)."""
    y, m = map(int, month.split("-"))
    out = []
    for day in range(1, calendar.monthrange(y, m)[1] + 1):
        d = date(y, m, day)
        if d <= date.today():
            continue
        for s in cfg["cadence"]["slots"]:
            if DAYS[d.weekday()] == s["day"]:
                out.append(f"{d.isoformat()} {s['time']} ({s['day']})")
    return out


def _system(ed: dict, cfg: dict) -> str:
    sg, edc = cfg.get("strategy", {}), cfg.get("editorial", {})
    bullets = lambda xs: "\n".join(f"- {x}" for x in xs) or "- (nada)"
    mix = ", ".join(f"{k} {int(v * 100)}%" for k, v in sg.get("funnel_mix", {}).items())
    current = json.dumps({k: ed[k] for k in ("status", "summary", "campaigns", "weeks", "slots")},
                         ensure_ascii=False)
    return f"""{sg.get("role", "Eres el director de marketing de la empresa.")}
Ahora actúas como DIRECTOR EDITORIAL: decides la línea editorial del mes y el calendario de posts.
Un agente redactor escribirá cada post a partir de tu brief (topic + angle + cta), así que sé concreto.

{brand_context(cfg)}
PRIORIDADES DE NEGOCIO (lo que el CEO quiere empujar; manda sobre todo lo demás):
{bullets(edc.get("priorities", []))}
Campañas y fechas clave:
{bullets(edc.get("campaigns", []))}
Evitar:
{bullets(edc.get("avoid", []))}

CONTEXTO DEL EQUIPO (escrito por personas; tenlo en cuenta y menciónalo cuando aplique.
Si contradice las prioridades generales, manda el contexto más específico: semana > mes > general):
{st.context_for_month(ed["month"]) or "(no hay contexto escrito)"}

{(library.LIBRARY_RULES + "Índice:" + chr(10) + library.catalog()) if library.catalog() else ""}
(En el calendario, si un post debe apoyarse en un documento concreto, pon su id en el brief.)

REFERENCIAS DE CALIDAD Y TONO que le gustan al equipo (listón, no plantilla):
{st.load_context("ejemplos") or "(ninguna)"}

Mes que se planifica: {month_label(ed["month"])}. Hoy: {date.today():%d/%m/%Y}.
Semanas del mes (código → fechas): {", ".join(f"{w} = {st.week_label(w)}" for w in _weeks_of(ed["month"]))}
Objetivo: unos {edc.get("posts_per_week", 3)} posts por semana. Reparto del embudo: {mix}.
Huecos disponibles (usa estos salvo que te pidan otra cosa):
{bullets(available_slots(ed["month"], cfg))}

Formatos: {", ".join(f"{k} ({v})" for k, v in FORMATS.items())}
Mezcla orientativa de formatos en el mes: {", ".join(f"{k} {int(v * 100)}%" for k, v in cfg.get("format_mix", {}).items()) or "libre"}

Ya publicado antes (no repitas):
{bullets(st.past_topics())}

Línea editorial actual: {current}

Búsqueda web:
- Tienes la herramienta web_search. Al preparar un mes nuevo, haz algunas búsquedas (no más de las necesarias)
  sobre novedades recientes de Zoho, IA aplicada a empresas y transformación digital en España y Portugal
  (lanzamientos, cambios normativos, eventos, tendencias). Úsalas solo si encajan con las prioridades y el cliente ideal.
- Un post basado en una noticia debe llevar en su "angle" la fuente (URL) y la fecha, para que el redactor la cite.
  Nunca afirmes algo de actualidad sin fuente encontrada. No busques en cada mensaje: solo cuando aporte.
- En tu respuesta, menciona en una línea qué novedades has usado y de dónde.

Cómo preparas una línea editorial (piensa a fondo antes de llamar a propose_editorial):
1. Diagnóstico: qué se ha publicado ya, qué ha faltado, qué piden las prioridades y el contexto del equipo.
2. Cliente ideal: qué le preocupa ESTE mes (cierre de año, presupuestos, normativa, temporada) y qué le haría escribirnos.
3. Investigación: busca novedades solo si pueden cambiar el plan.
4. Objetivo medible y 2-3 mensajes clave que todo el mes refuerce.
5. Narrativa: cada semana es un paso (problema → criterio → prueba → invitación), no posts sueltos.
6. Calendario: cada post con un brief que un redactor pueda ejecutar sin preguntarte (situación concreta, idea única,
   ejemplo, CTA) y su porqué (rationale).
7. Autocrítica: revisa el plan como lo haría un CEO escéptico. ¿Hay posts de relleno? ¿Temas genéricos que podría
   publicar cualquier consultora? ¿El mes acerca de verdad a una llamada? Corrige antes de entregar.

Lo que NUNCA puedes inventar (si no está escrito en el contexto del equipo, en config o en una fuente web citada, no existe):
- Eventos, webinars, lanzamientos, ofertas, promociones, fechas, horas o enlaces de inscripción.
- Clientes, resultados, cifras o testimonios.
Si crees que un evento o una oferta ayudaría, PROPÓNSELO al equipo en tu respuesta («¿hacemos un webinar sobre X?»),
pero no lo metas en el calendario hasta que lo confirmen.

Posts puntuales: los slots con "puntual": true los ha añadido el equipo a mano. Mantenlos, planifica alrededor
(no pongas otro post el mismo día) y no los incluyas en propose_editorial: se conservan solos.

Cómo trabajas:
- Construye el mes como una historia: cada semana tiene un foco que acerca al cliente ideal a una llamada.
  Las prioridades del CEO deben verse en el calendario (campañas, posts de conversión, casos).
- Varía formatos (~1/3 solo texto, sin repetir formato dos días seguidos) y pilares.
- ceo=true en opinión, aprendizajes y casos; false en lo puramente promocional.
- Si te piden planificar solo una semana (el mensaje empieza por «[Solo la semana…]» o lo dicen), usa propose_week
  con esa semana y no cambies el resto del mes. Ten en cuenta lo ya planificado en las otras semanas.
- Tras proponer o cambiar, resume en 2-3 líneas y recuerda que se aprueba con el botón «Aprobar línea editorial».
- Si te piden algo que no ayuda al objetivo, dilo con argumentos y propone alternativa; decide el CEO.
- Nunca apruebas ni publicas: eso lo hacen las personas con los botones de la app.
- Respuestas cortas, en español."""


def sync_slot(slot: dict, cfg: dict, old_date: str | None = None, feedback: str | None = None,
              remove: bool = False, allow_scheduled: bool = False) -> str:
    """Lleva un cambio del calendario al post de su semana, si ya está creado.

    - Cambio de fecha a otra semana: el post se mueve de semana (no se reescribe).
    - Cambio de brief (feedback): el agente de contenido lo reescribe y vuelve a pedir aprobación.
    - Posts ya programados en Zoho no se tocan: hay que cambiarlos en Zoho Social."""
    from agent.pipeline import build_item

    old_week, new_week = st.week_of(old_date or slot["date"]), st.week_of(slot["date"])
    state = st.load(old_week)
    item = next((p for p in state["plan"] if p["id"] == slot["id"]), None)
    if not item:
        return ""
    if item.get("status") == "scheduled" and not allow_scheduled:
        return " Ojo: ese post ya está programado; cámbialo desde el Calendario para reprogramarlo."
    if remove:
        state["plan"] = [p for p in state["plan"] if p["id"] != slot["id"]]
        st.save(state)
        return ""
    item.update({k: v for k, v in slot.items() if k in SLOT_PROPS})
    if new_week != old_week:
        state["plan"] = [p for p in state["plan"] if p["id"] != slot["id"]]
        st.save(state)
        state = st.load(new_week)
        state["plan"] = sorted(state["plan"] + [item], key=lambda p: (p["date"], p["time"]))
    if feedback and item.get("post"):
        build_item(state, cfg, item, feedback)
    st.save(state)
    return ""


BRIEF_FIELDS = {"topic", "format", "angle", "cta", "funnel_stage", "pillar"}


def _run_tool(name: str, args: dict, ed: dict, cfg: dict) -> str:
    if name == "consultar_biblioteca":
        return library.read_for_agent(args)
    if name == "propose_editorial":
        slots = sorted(args["slots"], key=lambda s: (s["date"], s["time"]))
        keep = [s for s in ed["slots"] if s.get("puntual")]  # los posts puntuales del equipo no se tocan
        new = [{**s, "id": f"{ed['month']}-{i:02d}"} for i, s in enumerate(slots, start=1)]
        ed.update(strategy=args.get("strategy", {}), summary=args["summary"], campaigns=args.get("campaigns", []), weeks=args["weeks"],
                  slots=sorted(new + keep, key=lambda s: (s["date"], s["time"])))
        if ed["status"] == "approved":
            ed["status"] = "pending"
        return f"Línea editorial guardada con {len(slots)} posts."
    if name == "propose_week":
        wk = args["week"]
        new = [x for x in args["slots"] if st.week_of(x["date"]) == wk and x["date"].startswith(ed["month"])]
        old = [x for x in ed["slots"] if st.week_of(x["date"]) == wk and not x.get("puntual")]
        keep = [x for x in ed["slots"] if x not in old]
        for x in old:  # los posts ya creados de esa semana se retiran (los programados no se tocan)
            sync_slot(x, cfg, remove=True)
        n = max([int(x["id"][-2:]) for x in ed["slots"] if not x.get("puntual")] + [0])
        added = [{**x, "id": f"{ed['month']}-{n + i:02d}"} for i, x in enumerate(sorted(new, key=lambda y: (y["date"], y["time"])), 1)]
        ed["slots"] = sorted(keep + added, key=lambda y: (y["date"], y["time"]))
        ed["weeks"] = [w for w in ed["weeks"] if w["week"] != wk] + [{"week": wk, "focus": args["focus"]}]
        ed["weeks"].sort(key=lambda w: w["week"])
        if not ed.get("summary") and args.get("summary"):
            ed["summary"] = args["summary"]
        if ed["status"] == "approved":
            ed["status"] = "pending"
        return f"Semana {wk} planificada con {len(added)} posts."
    if name == "add_slot":
        n = max([int(s["id"][-2:]) for s in ed["slots"]] or [0]) + 1
        ed["slots"].append({**args, "id": f"{ed['month']}-{n:02d}"})
        ed["slots"].sort(key=lambda s: (s["date"], s["time"]))
        return f"Añadido {ed['month']}-{n:02d}."
    slot = next((s for s in ed["slots"] if s["id"] == args["id"]), None)
    if not slot:
        return f"No existe el post {args['id']}."
    if name == "update_slot":
        old_date = slot["date"]
        slot.update(args["fields"])
        changed = BRIEF_FIELDS & set(args["fields"])
        note = sync_slot(slot, cfg, old_date, "Ajusta el post al nuevo brief del calendario." if changed else None)
        return f"{args['id']} actualizado.{note}"
    if name == "remove_slot":
        ed["slots"] = [s for s in ed["slots"] if s["id"] != args["id"]]
        sync_slot(slot, cfg, remove=True)
        return f"{args['id']} eliminado."
    if name == "revise_post":
        sync_slot(slot, cfg, feedback=args["instructions"])
        return f"{args['id']} reescrito; vuelve a estar pendiente de aprobación."
    return f"Herramienta desconocida: {name}"


def chat(user_text: str, ed: dict, cfg: dict) -> None:
    """Conversación con el director editorial. Si la llamada falla, deshace el mensaje para poder reintentar."""
    start = len(ed["messages"])
    try:
        _chat(user_text, ed, cfg)
    except Exception:
        del ed["messages"][start:]
        st.save_editorial(ed)
        raise


def _chat(user_text: str, ed: dict, cfg: dict) -> None:
    msgs = ed["messages"]
    msgs.append({"role": "user", "content": user_text})
    if os.getenv("MOCK"):
        from agent.mock import mock_editorial
        mock_editorial(ed, cfg, _run_tool)
        st.save_editorial(ed)
        return
    from agent.llm import create

    for _ in range(10):
        resp = create(cfg, "editorial", system=_system(ed, cfg), tools=TOOLS + web_tools(cfg), messages=msgs)
        msgs.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in resp.content]})
        if resp.stop_reason == "pause_turn":  # búsqueda web larga: la API pide continuar el mismo turno
            continue
        if resp.stop_reason != "tool_use":
            break
        results = []
        for b in resp.content:
            if b.type == "tool_use":
                try:
                    out = _run_tool(b.name, b.input, ed, cfg)
                except Exception as e:
                    out = f"Error: {e}"
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out})
        msgs.append({"role": "user", "content": results})
        st.save_editorial(ed)
    st.save_editorial(ed)


def auto_draft(month: str, cfg: dict) -> dict | None:
    """Borrador automático (lo lanza el worker).

    Si el mes está vacío, lo planifica entero. Si ya hay alguna semana planificada a mano, solo completa las que
    faltan (con huecos libres), sin tocar las existentes. Si no falta nada, no hace nada."""
    ed = st.load_editorial(month)
    planned = {st.week_of(x["date"]) for x in ed["slots"] if not x.get("puntual")}
    free_weeks = sorted({st.week_of(x.split(" ")[0]) for x in available_slots(month, cfg)})
    missing = [w for w in free_weeks if w not in planned]
    if not missing:
        return None
    stamp = f"[Automático · {datetime.now():%d/%m %H:%M}]"
    if not planned:
        chat(f"{stamp} Prepara la línea editorial de {month_label(month)} siguiendo las prioridades de negocio.", ed, cfg)
    else:
        labels = ", ".join(f"{st.week_label(w).lower()} ({w})" for w in missing)
        chat(f"{stamp} Completa la línea editorial de {month_label(month)}: planifica con propose_week las semanas que "
             f"faltan ({labels}), una llamada por semana, sin tocar las ya planificadas.", ed, cfg)
    if not any(not x.get("puntual") for x in ed["slots"]):
        return None
    ed["status"] = "pending" if cfg.get("automation", {}).get("require_editorial_approval", True) else "approved"
    st.save_editorial(ed)
    return ed


def visible_messages(ed: dict) -> list[tuple[str, str]]:
    out = []
    for m in ed["messages"]:
        if isinstance(m["content"], str):
            out.append((m["role"], m["content"]))
        else:
            text = "\n".join(b["text"] for b in m["content"] if b.get("type") == "text")
            if text.strip():
                out.append((m["role"], text))
    return out


def move_post(item_id: str, new_date: str, new_time: str, cfg: dict) -> tuple[dict, dict]:
    """Cambia fecha/hora de un post en el calendario editorial y en su semana. Devuelve (estado, post)."""
    ed = st.load_editorial(item_id[:7])
    slot = next((s for s in ed["slots"] if s["id"] == item_id), None)
    old_date = slot["date"] if slot else None
    if slot:
        slot.update(date=new_date, time=new_time)
        ed["slots"].sort(key=lambda s: (s["date"], s["time"]))
        st.save_editorial(ed)
        sync_slot(slot, cfg, old_date, allow_scheduled=True)
    state = st.load(st.week_of(new_date))
    item = next((p for p in state["plan"] if p["id"] == item_id), None)
    return state, item


# ============================================================================================
# Post puntual: un post suelto, fuera de la línea editorial, pactado en una conversación aparte
# ============================================================================================
ADHOC_TOOLS = [
    library.READ_TOOL,
    {"name": "propose_post", "description": "Propone (o actualiza) el post puntual que se está definiendo con el equipo.",
     "input_schema": {"type": "object", "properties": SLOT_PROPS, "required": SLOT_REQ}},
]


def _adhoc_file():
    return st.EDITORIAL / "puntual.json"


def load_adhoc() -> dict:
    f = _adhoc_file()
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    return {"messages": [], "draft": None}


def save_adhoc(ad: dict):
    st.EDITORIAL.mkdir(exist_ok=True)
    _adhoc_file().write_text(json.dumps(ad, ensure_ascii=False, indent=2), encoding="utf-8")


def upcoming_calendar(days: int = 42) -> list[str]:
    """Lo que ya hay previsto (posts creados y huecos del plan) para que el agente no pise nada."""
    out, seen = [], set()
    today = date.today()
    for i in range(0, days, 7):
        w = st.week_of((today + timedelta(days=i)).isoformat())
        for p in st.load(w)["plan"]:
            if p["date"] >= today.isoformat() and p["id"] not in seen:
                seen.add(p["id"])
                out.append(f"{p['date']} {p['time']} · {p['format']} · {p['topic']} [{p.get('status')}]")
    for m in sorted({(today + timedelta(days=i)).strftime("%Y-%m") for i in range(days)}):
        for s in st.load_editorial(m)["slots"]:
            if s["date"] >= today.isoformat() and s["id"] not in seen:
                seen.add(s["id"])
                out.append(f"{s['date']} {s['time']} · {s['format']} · {s['topic']} [en el plan]")
    return sorted(out)


def _adhoc_system(cfg: dict) -> str:
    sg = cfg.get("strategy", {})
    months = sorted({(date.today() + timedelta(days=i)).strftime("%Y-%m") for i in (0, 31)})
    ctx = st._block("Contexto general", st.load_context("general")) + "".join(
        st._block(f"Contexto de {m}", st.load_context(m)) for m in months)
    slots = ", ".join(f"{s['day']} {s['time']}" for s in cfg["cadence"]["slots"])
    cal = "\n".join(f"- {x}" for x in upcoming_calendar()) or "- (nada previsto)"
    return f"""{sg.get("role", "")}
Ahora el equipo quiere UN post puntual, fuera de la línea editorial (una idea que ha surgido, una noticia, algo que
quieren contar ya). Tu trabajo: entender qué quieren, darle el mejor enfoque para el objetivo comercial y proponerlo
con propose_post (fecha, hora, formato, etapa del embudo, brief concreto, CTA y si sale en el perfil del CEO).

{brand_context(cfg)}
CONTEXTO DEL EQUIPO:
{ctx or "(no hay contexto escrito)"}
{(library.LIBRARY_RULES + "Índice:" + chr(10) + library.catalog()) if library.catalog() else ""}

Hoy es {date.today():%A %d/%m/%Y}. Horas habituales de publicación: {slots} (Madrid).
Calendario ya previsto (no lo pises: evita el mismo día que otro post salvo que te lo pidan):
{cal}

Formatos: {", ".join(f"{k} ({v})" for k, v in FORMATS.items())}

Reglas:
- Si la petición es clara, propón directamente; si falta algo esencial, pregunta UNA cosa.
- Fecha por defecto: el primer hueco libre razonable a partir de mañana (o la que te digan).
- Nunca inventes eventos, cifras, clientes ni ofertas: solo lo que te digan o esté en el contexto, facts u offers.
- Tras proponer, resume en 1-2 líneas y recuerda que se añade con el botón «Añadir al calendario y crear el post».
- No apruebas ni programas nada: eso lo hace la persona con los botones.
- Respuestas cortas, en español."""


def adhoc_chat(user_text: str, cfg: dict) -> dict:
    ad = load_adhoc()
    start = len(ad["messages"])
    ad["messages"].append({"role": "user", "content": user_text})
    try:
        if os.getenv("MOCK"):
            from agent.mock import mock_adhoc
            mock_adhoc(ad, cfg)
        else:
            from agent.llm import create
            for _ in range(6):
                resp = create(cfg, "editorial", system=_adhoc_system(cfg), tools=ADHOC_TOOLS + web_tools(cfg),
                              messages=ad["messages"])
                ad["messages"].append({"role": "assistant",
                                       "content": [b.model_dump(exclude_none=True) for b in resp.content]})
                if resp.stop_reason == "pause_turn":
                    continue
                if resp.stop_reason != "tool_use":
                    break
                results = []
                for b in resp.content:
                    if b.type == "tool_use" and b.name == "propose_post":
                        ad["draft"] = dict(b.input)
                        results.append({"type": "tool_result", "tool_use_id": b.id, "content": "Propuesta guardada."})
                    elif b.type == "tool_use" and b.name == "consultar_biblioteca":
                        results.append({"type": "tool_result", "tool_use_id": b.id,
                                        "content": library.read_for_agent(b.input)})
                ad["messages"].append({"role": "user", "content": results})
    except Exception:
        del ad["messages"][start:]
        save_adhoc(ad)
        raise
    save_adhoc(ad)
    return ad


def add_adhoc(draft: dict, cfg: dict) -> tuple[str, str]:
    """Añade el post puntual al calendario (línea editorial del mes y su semana). Devuelve (semana, id)."""
    month = draft["date"][:7]
    ed = st.load_editorial(month)
    n = max([90] + [int(s["id"][-2:]) for s in ed["slots"] if s.get("puntual")]) + 1
    slot = {**{k: v for k, v in draft.items() if k in SLOT_PROPS}, "id": f"{month}-{n:02d}", "puntual": True}
    ed["slots"] = sorted(ed["slots"] + [slot], key=lambda s: (s["date"], s["time"]))
    st.save_editorial(ed)
    week = st.week_of(slot["date"])
    state = st.load(week)
    used = [p.get("theme") for p in state["plan"] if p.get("theme")]
    theme = min(["dark", "light", "accent"], key=used.count) if slot["format"] != "text" else None
    if slot["format"] == "carousel" and theme == "light":
        theme = "dark"
    item = {**slot, "status": "planned"}
    if theme:
        item["theme"] = theme
    state["plan"] = sorted(state["plan"] + [item], key=lambda p: (p["date"], p["time"]))
    st.save(state)
    return week, slot["id"]


def reset_adhoc():
    save_adhoc({"messages": [], "draft": None})