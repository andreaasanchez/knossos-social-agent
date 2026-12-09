"""Agente 2 (creador de contenido) y acciones: generar la semana, regenerar un post y programar."""
import copy
import os
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from agent import state as st
from agent.content import generate_post
from agent.visuals import carousel_pdf, render_post, render_shot, render_x_summary

THEMES = ["dark", "light", "accent"]


def assign_themes(plan: list[dict]):
    """Alterna fondos para que dos posts con imagen seguidos nunca tengan el mismo estilo."""
    last = None
    for i, p in enumerate(sorted(plan, key=lambda x: (x["date"], x["time"]))):
        if p["format"] == "text":
            continue
        options = [t for t in THEMES if t != last]
        if p["format"] == "carousel":  # el carrusel alterna internamente; su portada no puede ser 'light'
            options = [t for t in options if t != "light"] or ["dark"]
        p["theme"] = options[i % len(options)]
        last = p["theme"]


def _pdf(item: dict, out):
    item.pop("pdf", None)
    if item["format"] == "carousel" and len(item["images"]) > 1:
        item["pdf"] = carousel_pdf(item["images"], out / f"p{item['id']}-v{item['version']}.pdf")


OWN_MODES = {"frame": "Enmarcada con la marca (titular + captura)", "replace": "Tal cual, en lugar de la imagen del agente",
             "append": "Tal cual, además de la imagen del agente"}


def save_own_image(state: dict, item: dict, filename: str, data: bytes) -> str:
    """Guarda la imagen subida (como PNG, tamaño razonable) en la carpeta de la semana."""
    import io

    from PIL import Image
    out = st.week_dir(state["week"]) / "img"
    out.mkdir(parents=True, exist_ok=True)
    im = Image.open(io.BytesIO(data))
    im = im.convert("RGBA") if im.mode in ("P", "LA") else im.convert("RGB") if im.mode not in ("RGB", "RGBA") else im
    im.thumbnail((2400, 2400))
    path = out / f"p{item['id']}-own-{(item.get('version') or 0) + 1}.png"
    im.save(path, "PNG", optimize=True)
    return str(path)


def apply_own_image(state: dict, cfg: dict, item: dict, out=None):
    """Aplica la imagen propia del post (si la hay) sobre las imágenes generadas."""
    own = item.get("own")
    if not own or not own.get("path"):
        return
    out = out or st.week_dir(state["week"]) / "img"
    path = st.local_path(own["path"])
    generated = [x for x in item.get("images", []) if "-own-" not in x and not x.endswith("-shot.png")]
    if own.get("mode") == "replace":
        item["images"] = [path]
    elif own.get("mode") == "append":
        item["images"] = generated + [path]
    else:
        if not item.get("theme"):
            item["theme"] = "dark"
        item["images"] = [render_shot(item, cfg, path, out, f"p{item['id']}-v{item.get('version') or 0}")]
    item.pop("pdf", None)
    if len(item["images"]) > 1:
        item["pdf"] = carousel_pdf(item["images"], out / f"p{item['id']}-v{item.get('version') or 0}.pdf")


def x_summary(state: dict, cfg: dict, item: dict, out=None):
    """Si se publica en X y el post tiene más de 4 imágenes (carrusel), prepara una imagen resumen para X."""
    item.pop("x_image", None)
    if "twitter" not in cfg.get("channels", []) or len(item.get("images", [])) <= 4:
        return
    if item["format"] != "carousel" or not (item.get("x_visual") or item["post"]["visual"]).get("slides"):
        return  # sin slides que resumir: X recibirá las 4 primeras imágenes
    out = out or st.week_dir(state["week"]) / "img"
    item["x_image"] = render_x_summary(item, cfg, out, f"p{item['id']}-v{item.get('version') or 0}")


def rerender(state: dict, cfg: dict, item: dict):
    """Vuelve a dibujar las imágenes con el texto/estilo actual, sin llamar a la IA."""
    out = st.week_dir(state["week"]) / "img"
    version = (item.get("version") or 0) + 1
    item["version"] = version
    item["images"] = render_post(item, cfg, out, f"p{item['id']}-v{version}") if item["format"] != "text" else []
    _pdf(item, out)
    apply_own_image(state, cfg, item, out)
    x_summary(state, cfg, item, out)
    mark_changed(item)


def mark_changed(item: dict):
    """Tras un cambio: si ya estaba programado, queda pendiente de reprogramar; si no, vuelve a pedir aprobación."""
    if item.get("status") == "scheduled":
        item["dirty"] = True
    else:
        item["status"] = "generated"


def build_item(state: dict, cfg: dict, item: dict, feedback: str | None = None):
    item["post"] = generate_post(cfg, item, feedback)
    item.pop("x_visual", None)
    item["images"] = []
    # cada versión nueva cambia el identificador de los cuadros de texto de la app, para que muestren el texto nuevo
    item["version"] = (item.get("version") or 0) + 1
    item.pop("pdf", None)
    if item["format"] != "text":
        out = st.week_dir(state["week"]) / "img"
        item["images"] = render_post(item, cfg, out, f"p{item['id']}-v{item['version']}")
        _pdf(item, out)
    apply_own_image(state, cfg, item)  # la captura propia se mantiene aunque la IA reescriba el post
    x_summary(state, cfg, item)
    item["status"] = "generated"


def generate_all(state: dict, cfg: dict, progress=None, only_ids: set | None = None):
    todo = [p for p in state["plan"] if p.get("status", "planned") == "planned"
            and (only_ids is None or p["id"] in only_ids)]
    assign_themes(state["plan"])
    for n, item in enumerate(todo, start=1):
        if progress:
            progress(n, len(todo), item)
        build_item(state, cfg, item)
        st.save(state)
    state["stage"] = "content"
    st.save(state)


def pending_for_week(week: str) -> list[dict]:
    """Posts de la semana aprobados en la línea editorial (o puntuales) que aún no tienen contenido."""
    slots, _ = st.approved_slots_for_week(week)
    state = st.load(week)
    have = {p["id"] for p in state["plan"]}
    return sorted([s for s in slots if s["id"] not in have] +
                  [p for p in state["plan"] if p.get("status", "planned") == "planned"],
                  key=lambda x: (x["date"], x["time"]))


def generate_week(week: str, cfg: dict, progress=None, only_ids: set | None = None) -> tuple[dict, str]:
    """Agente 2: crea los posts de la semana a partir de la línea editorial aprobada.

    Con only_ids crea solo esos posts. Devuelve (estado, motivo). Idempotente: solo crea lo que aún no existe."""
    slots, missing = st.approved_slots_for_week(week)
    state = st.load(week)
    have = {p["id"] for p in state["plan"]}
    new = [{**copy.deepcopy(s), "status": "planned"} for s in slots
           if s["id"] not in have and (only_ids is None or s["id"] in only_ids)]
    unfinished = [p for p in state["plan"] if p.get("status", "planned") == "planned"
                  and (only_ids is None or p["id"] in only_ids)]
    if not new and not unfinished:
        return state, "sin_linea_editorial" if missing and not slots else "nada_nuevo"
    state["plan"] = sorted(state["plan"] + new, key=lambda p: (p["date"], p["time"]))
    st.save(state)
    generate_all(state, cfg, progress, only_ids)
    return state, "ok"


def _send(zs, item, copy_, when, log, label):
    medias = [zs.upload_image(f, item["post"]["alt_text"]) for f in item["images"]]
    per_network = {}
    if "twitter" in copy_ and item.get("x_image") and st.local_path(item["x_image"]) and Path(st.local_path(item["x_image"])).exists():
        per_network["twitter"] = [zs.upload_image(st.local_path(item["x_image"]), item["post"]["alt_text"])]
    body = zs.build_post(copy_, medias, int(when.timestamp() * 1000), per_network)
    from agent.zoho_social import validation_errors

    errors = validation_errors(zs.validate(body))
    if errors:
        log.append(f"✖ {label}: Zoho no lo acepta → {errors}")
        return None
    res = zs.schedule(body)
    data = res.get("data", [])
    if data and all(d.get("success") for d in data):
        extra = " (queda pendiente de aprobación dentro de Zoho Social)" if any(d.get("is_approval_needed") for d in data) else ""
        log.append(f"✔ {label}: programado para {when:%d/%m %H:%M}{extra}")
        return [d.get("post_id") for d in data]
    log.append(f"✖ {label}: " + "; ".join(d.get("message", "") for d in data) if data else f"✖ {label}: {res}")
    return None


def dry_run_mode() -> bool:
    return bool(os.getenv("ZOHO_DRY_RUN")) or not os.getenv("ZOHO_REFRESH_TOKEN")


def schedule_item(state: dict, cfg: dict, item: dict) -> list[str]:
    """Programa en Zoho Social un post aprobado (página de empresa + CEO si toca)."""
    from agent.zoho_social import ZohoSocial

    tz = ZoneInfo(cfg["cadence"]["timezone"])
    ceo = cfg.get("ceo", {})
    when = datetime.fromisoformat(f"{item['date']}T{item['time']}").replace(tzinfo=tz)
    if when <= datetime.now(tz):
        return [f"✖ La fecha ({when:%d/%m %H:%M}) ya ha pasado: cámbiala en el chat editorial."]
    # solo las redes conectadas en config.yaml → channels (aunque el post tenga textos de otras redes)
    networks = [n for n in (item.get("networks") or cfg["channels"]) if n in cfg["channels"]]
    jobs = [("Empresa", {k: v for k, v in item["post"]["copy"].items() if k in networks}, when)]
    if ceo.get("enabled") and item.get("ceo") and item["post"]["copy"].get("linkedinprofile"):
        jobs.append(("CEO", {"linkedinprofile": item["post"]["copy"]["linkedinprofile"]},
                     when + timedelta(minutes=ceo.get("offset_minutes", 150))))
    log = []
    if dry_run_mode():
        log = [f"• {label}: {t:%d/%m %H:%M} en {', '.join(c)} (simulación: Zoho no configurado o ZOHO_DRY_RUN)"
               for label, c, t in jobs]
        item["status"] = "scheduled"
    else:
        zs = ZohoSocial()
        for label, c, t in jobs:
            if label in item.get("scheduled_parts", []):
                continue
            got = _send(zs, item, c, t, log, label)
            if got:
                item.setdefault("scheduled_parts", []).append(label)
                item.setdefault("zoho_ids", {})[label] = got
        item["status"] = "scheduled" if len(item.get("scheduled_parts", [])) == len(jobs) else "approved"
    item["schedule_log"] = log
    item.pop("dirty", None)
    st.save(state)
    return log


def unschedule_item(state: dict, cfg: dict, item: dict) -> list[str]:
    """Cancela en Zoho Social lo programado de este post (empresa y CEO). Devuelve errores si los hay."""
    from agent.zoho_social import ZohoSocial

    errors = []
    if not dry_run_mode():
        zs = ZohoSocial()
        for label, ids in list(item.get("zoho_ids", {}).items()):
            for pid in ids:
                try:
                    zs.delete_scheduled(pid)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"✖ {label}: no se pudo cancelar en Zoho ({e}). Bórralo a mano en Zoho Social.")
            if not errors:
                item["zoho_ids"].pop(label, None)
    if not errors:
        item["scheduled_parts"] = []
        item["status"] = "approved"
    st.save(state)
    return errors


def reschedule_item(state: dict, cfg: dict, item: dict) -> list[str]:
    """Edición de un post ya programado: cancela el antiguo en Zoho y programa la versión nueva."""
    tz = ZoneInfo(cfg["cadence"]["timezone"])
    when = datetime.fromisoformat(f"{item['date']}T{item['time']}").replace(tzinfo=tz)
    if when <= datetime.now(tz):
        return ["✖ La nueva fecha ya ha pasado."]
    errors = unschedule_item(state, cfg, item)
    if errors:
        return errors + ["No se ha reprogramado para no duplicar el post."]
    return ["↺ Cancelado el post anterior."] + schedule_item(state, cfg, item)