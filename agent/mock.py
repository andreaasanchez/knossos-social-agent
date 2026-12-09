"""Respuestas de ejemplo para probar la app sin API (MOCK=1)."""
from datetime import date, timedelta

LINK = "https://knossosconsulting.com/servicios-transformacion-digital/"

VISUALS = {
    "insight": {"headline": "La IA no ordena tu CRM. Lo amplifica.",
                "body": "Primero datos y procesos claros. Después, agentes que trabajan sobre ellos."},
    "question": {"headline": "¿Cuántas veces se escribe el mismo dato en tu empresa?",
                 "body": "Si la respuesta es más de una, hay un proceso esperando a ser diseñado."},
    "compare": {"headline": "Del pedido a la factura",
                "before": ["Pedido por email", "Copiar datos a Excel", "Factura a mano a fin de mes"],
                "after": ["Pedido entra en Zoho CRM", "Deluge crea la factura en Books", "Cobro y aviso automáticos"]},
    "steps": {"headline": "Un cliente nuevo, un solo alta",
              "steps": ["Deal ganado: el Blueprint pide los datos fiscales", "Deluge crea el cliente en Zoho Books",
                        "Zoho Flow abre el proyecto de onboarding", "Email de bienvenida y aviso en Cliq"]},
    "carousel": {"headline": "5 señales de que tu CRM se ha quedado pequeño",
                 "body": "Lo que vemos antes de casi todos nuestros proyectos de Zoho.",
                 "slides": [{"title": "El Excel manda", "body": "Las decisiones salen de hojas que alguien exporta cada lunes."},
                            {"title": "Nadie se fía del pipeline", "body": "Cada comercial interpreta las etapas a su manera."},
                            {"title": "Ventas y servicio no se hablan", "body": "Soporte no ve lo que se vendió ni lo que se prometió."},
                            {"title": "Todo pasa por una persona", "body": "Si quien conoce las automatizaciones se va, se para todo."}],
                 "cta": "¿Te reconoces en tres o más?"},
    "checklist": {"headline": "¿Está tu CRM listo para 2027?",
                  "items": ["Cada deal tiene un único responsable", "Las etapas significan lo mismo para todos",
                            "Nadie exporta a Excel para decidir", "Ventas y soporte ven el mismo cliente",
                            "Los informes salen solos cada lunes"]},
    "myth": {"headline": "Automatizar no es lo que crees",
             "pairs": [{"myth": "Automatizar es para empresas grandes", "reality": "Una pyme recupera horas cada semana desde el primer flujo"},
                       {"myth": "Hay que cambiar todas las herramientas", "reality": "Se empieza conectando lo que ya usas"}]},
    "code": {"headline": "Crear el cliente en Books al ganar un deal", "language": "Deluge",
             "code": "deal = zoho.crm.getRecordById(\"Deals\", dealId);\ncustomer = Map();\ncustomer.put(\"contact_name\", deal.get(\"Account_Name\").get(\"name\"));\nresp = zoho.books.createRecord(\"contacts\", orgId, customer);\ninfo resp;",
             "body": "Cinco líneas que evitan dar de alta al mismo cliente dos veces."},
    "event": {"headline": "Agentes de IA conectados a tu Zoho CRM",
              "event": {"day": "10", "month": "dic", "details": "17:00 · Webinar online · 45 min", "cta": "Inscríbete gratis"}},
    "case": {"headline": "Migrar el call center sin parar la operación",
             "case": {"client": "Homeserve", "challenge": "Migrar el call center en España y Portugal",
                      "solution": "Plan por fases, formación y acompañamiento", "result": "Migración sin afectar a la operación"}},
    "text": {},
}


def mock_post(item: dict) -> dict:
    t = item["topic"]
    return {"copy": {"linkedinpage": f"{t}.\n\n(Texto de ejemplo para LinkedIn.)\n\n{LINK}\n\n#ZohoCRM #Automatización",
                     "twitter": f"{t}. {LINK}", "facebookpage": f"{t}. {LINK}",
                     "linkedinprofile": f"Esta semana he vuelto a verlo: {t.lower()}.\n\n(Versión de ejemplo del CEO.)"},
            "visual": VISUALS.get(item["format"], {}), "alt_text": t}


def mock_editorial(ed, cfg, run_tool):
    from agent.editorial import available_slots
    import re
    last = ed["messages"][-1]["content"] if ed["messages"] else ""
    m = re.search(r"\((\d{4}-W\d{2})\)", last if isinstance(last, str) else "")
    if m:
        wk = m.group(1)
        from agent import state as S
        free = [x.split(" ")[:2] for x in available_slots(ed["month"], cfg) if S.week_of(x.split(" ")[0]) == wk]
        slots = [{"date": d, "time": t, "pillar": "Automatización", "topic": f"Post de ejemplo {i}", "angle": "Brief demo",
                  "format": "text" if i % 2 else "insight", "funnel_stage": "autoridad", "cta": "Comentar", "ceo": True}
                 for i, (d, t) in enumerate(free, 1)]
        run_tool("propose_week", {"week": wk, "focus": "Semana de ejemplo", "slots": slots,
                                  "summary": "Resumen de ejemplo (modo demo)."}, ed, cfg)
        ed["messages"].append({"role": "assistant", "content": [{"type": "text", "text": f"He planificado la semana {wk}."}]})
        return
    if not any(not x.get("puntual") for x in ed["slots"]):
        free = [x.split(" ")[:2] for x in available_slots(ed["month"], cfg)][:8]
        ideas = [("compare", "Automatización", "Del pedido a la factura sin copiar y pegar", "autoridad", True),
                 ("text", "Agentes de IA", "Por qué el primer proyecto de IA suele ser ordenar el CRM", "autoridad", True),
                 ("carousel", "Zoho", "5 señales de que tu CRM se ha quedado pequeño", "conversion", False),
                 ("question", "Automatización", "¿Cuántas veces se escribe el mismo dato en tu empresa?", "prueba", True)]
        slots = []
        for i, (d, t) in enumerate(free):
            f, pil, top, fun, ceo = ideas[i % 4]
            slots.append({"date": d, "time": t, "pillar": pil, "topic": top, "angle": "Brief de ejemplo",
                          "format": f, "funnel_stage": fun, "cta": "Llamada para analizar tu caso", "ceo": ceo})
        weeks = sorted({__import__("agent.state", fromlist=["x"]).week_of(s["date"]) for s in slots})
        run_tool("propose_editorial", {
            "summary": "Mes centrado en ordenar procesos antes de aplicar IA. Empujamos implantaciones de Zoho CRM "
                       "y cerramos cada semana con un post de conversión hacia la llamada.",
            "campaigns": [{"name": "Procesos en orden", "goal": "Llamadas de diagnóstico", "service": "Zoho CRM"}],
            "weeks": [{"week": w, "focus": "Del caos al proceso"} for w in weeks], "slots": slots}, ed, cfg)
        reply = "He preparado la línea editorial del mes. Revísala y apruébala cuando te encaje."
    else:
        reply = "(Modo demo) Entendido. Con la API real aplicaría ese cambio a la línea editorial."
    ed["messages"].append({"role": "assistant", "content": [{"type": "text", "text": reply}]})


def mock_adhoc(ad, cfg):
    from datetime import date, timedelta
    d = date.today() + timedelta(days=2)
    ad["draft"] = {"date": d.isoformat(), "time": "11:00", "pillar": "IA aplicada con los pies en el suelo",
                   "topic": ad["messages"][-1]["content"][:80], "angle": "Brief de ejemplo (modo demo)",
                   "format": "insight", "funnel_stage": "autoridad", "cta": "Comentar", "ceo": True}
    ad["messages"].append({"role": "assistant", "content": [{"type": "text", "text":
        "(Modo demo) Te propongo este post. Si te encaja, añádelo al calendario y lo creo."}]})