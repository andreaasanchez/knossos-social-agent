"""Estado de cada semana en weeks/<AAAA-Www>/state.json.

Etapas: planning → content → scheduled
Estado de cada post: planned → generated → approved | discarded → scheduled
"""
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEEKS = ROOT / "weeks"


def current_week() -> str:
    y, w, _ = date.today().isocalendar()
    return f"{y}-W{w:02d}"


def week_dir(week: str) -> Path:
    d = WEEKS / week
    d.mkdir(parents=True, exist_ok=True)
    return d


def local_path(p: str) -> str:
    """Rutas de imágenes guardadas en otro ordenador (p. ej. al pasar del portátil al servidor) → rutas de aquí."""
    if not p or Path(p).exists():
        return p
    parts = Path(p).parts
    if "weeks" in parts:
        return str(ROOT.joinpath(*parts[parts.index("weeks"):]))
    return p


def load(week: str) -> dict:
    f = week_dir(week) / "state.json"
    if f.exists():
        state = json.loads(f.read_text(encoding="utf-8"))
        for it in state.get("plan", []):
            if it.get("images"):
                it["images"] = [local_path(x) for x in it["images"]]
            if it.get("pdf"):
                it["pdf"] = local_path(it["pdf"])
            if it.get("x_image"):
                it["x_image"] = local_path(it["x_image"])
        return state
    return {"week": week, "stage": "planning", "messages": [], "plan": []}


def save(state: dict):
    f = week_dir(state["week"]) / "state.json"
    f.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def past_topics(limit: int = 60) -> list[str]:
    """Temas ya programados en semanas anteriores, para no repetir."""
    topics = []
    for f in sorted(WEEKS.glob("*/state.json")):
        s = json.loads(f.read_text(encoding="utf-8"))
        topics += [f"{p['date']}: {p['topic']}" for p in s["plan"] if p.get("status") == "scheduled"]
    return topics[-limit:]


def item(state: dict, pid: int) -> dict:
    return next(p for p in state["plan"] if p["id"] == pid)


# ---------- línea editorial mensual: editorial/<AAAA-MM>.json ----------
EDITORIAL = ROOT / "editorial"


def week_of(d: str) -> str:
    y, w, _ = date.fromisoformat(d).isocalendar()
    return f"{y}-W{w:02d}"


def load_editorial(month: str) -> dict:
    f = EDITORIAL / f"{month}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    return {"month": month, "status": "draft", "summary": "", "campaigns": [], "weeks": [],
            "slots": [], "messages": []}


def save_editorial(ed: dict):
    EDITORIAL.mkdir(exist_ok=True)
    (EDITORIAL / f"{ed['month']}.json").write_text(json.dumps(ed, ensure_ascii=False, indent=2), encoding="utf-8")


def approved_slots_for_week(week: str) -> tuple[list[dict], bool]:
    """Slots aprobados de la semana y si falta aprobar alguna línea editorial que la cubre."""
    y, w = week.split("-W")
    monday = date.fromisocalendar(int(y), int(w), 1)
    months = {(monday + timedelta(days=i)).strftime("%Y-%m") for i in range(7)}
    slots, missing = [], False
    for m in sorted(months):
        ed = load_editorial(m)
        in_week = [s for s in ed["slots"] if week_of(s["date"]) == week]
        if ed["status"] == "approved":
            slots += in_week
        elif in_week or not ed["slots"]:
            missing = True
    return sorted(slots, key=lambda s: (s["date"], s["time"])), missing


# ---------- contexto escrito por el equipo: context/general.md, context/<AAAA-MM>.md, context/<AAAA-Www>.md ----------
CONTEXT = ROOT / "context"


def load_context(key: str) -> str:
    f = CONTEXT / f"{key}.md"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def save_context(key: str, text: str):
    CONTEXT.mkdir(exist_ok=True)
    (CONTEXT / f"{key}.md").write_text(text.strip() + "\n", encoding="utf-8")


def _block(title: str, text: str) -> str:
    return f"### {title}\n{text.strip()}\n" if text.strip() else ""


def context_for_month(month: str) -> str:
    """General + mes + todas las semanas que tocan ese mes (para el director editorial)."""
    y, m = map(int, month.split("-"))
    first = date(y, m, 1)
    weeks, d = [], first
    while d.month == m:
        w = week_of(d.isoformat())
        if w not in weeks:
            weeks.append(w)
        d += timedelta(days=1)
    out = _block("Contexto general", load_context("general")) + _block(f"Contexto de {month}", load_context(month))
    out += "".join(_block(f"Contexto de la semana {w}", load_context(w)) for w in weeks)
    return out


def context_for_date(d: str) -> str:
    """General + mes + semana de un post concreto (para el agente de contenido)."""
    return (_block("Contexto general", load_context("general"))
            + _block(f"Contexto de {d[:7]}", load_context(d[:7]))
            + _block(f"Contexto de la semana {week_of(d)}", load_context(week_of(d))))


MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def week_label(week: str) -> str:
    """'2026-W50' → 'Semana del 7 al 13 dic'. Si cruza de mes: 'Semana del 28 dic al 3 ene'."""
    y, w = week.split("-W")
    mon = date.fromisocalendar(int(y), int(w), 1)
    sun = mon + timedelta(days=6)
    if mon.month == sun.month:
        return f"Semana del {mon.day} al {sun.day} {MESES_CORTOS[sun.month - 1]}"
    return f"Semana del {mon.day} {MESES_CORTOS[mon.month - 1]} al {sun.day} {MESES_CORTOS[sun.month - 1]}"


# ---------- ofertas (CTAs) y datos verificados, editables desde la app: context/offers.json, context/facts.json ----------
STAGES = {"conversion": "🎯 Conversión", "prueba": "🏆 Prueba", "autoridad": "🧠 Autoridad", "cualquiera": "Cualquiera"}


def load_offers(cfg: dict) -> list[dict]:
    """Ofertas activas. Si nunca se han editado en la app, se toman de config.yaml."""
    f = CONTEXT / "offers.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    out = []
    for o in cfg.get("strategy", {}).get("offers", []):
        parts = [x.strip() for x in str(o.get("use_for", "conversion")).split(",")]
        stage = parts[0] if parts[0] in STAGES else "cualquiera"
        out.append({"active": True, "name": o.get("name", ""), "url": o.get("url", ""), "stage": stage,
                    "notes": ", ".join(parts[1:])})
    return out


def save_offers(offers: list[dict]):
    CONTEXT.mkdir(exist_ok=True)
    (CONTEXT / "offers.json").write_text(json.dumps(offers, ensure_ascii=False, indent=2), encoding="utf-8")


def load_facts(cfg: dict) -> list[str]:
    """Datos y cifras verificados (única fuente de cifras). Si nunca se han editado en la app, de config.yaml."""
    f = CONTEXT / "facts.json"
    if f.exists():
        return [x["text"] for x in json.loads(f.read_text(encoding="utf-8")) if x.get("active", True) and x.get("text")]
    return list(cfg.get("facts", []))


def load_facts_rows(cfg: dict) -> list[dict]:
    f = CONTEXT / "facts.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    return [{"active": True, "text": t} for t in cfg.get("facts", [])]


def save_facts(rows: list[dict]):
    CONTEXT.mkdir(exist_ok=True)
    (CONTEXT / "facts.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")