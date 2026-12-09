"""Proceso automático: corre siempre (o por cron) y no hace falta lanzarlo a mano.

- Día `automation.editorial_day` de cada mes → el director editorial prepara el mes siguiente y avisa.
- Cada `automation.content_weekday` a `content_time` → el agente de contenido crea los posts de la
  semana siguiente (solo de la línea editorial aprobada) y avisa para revisarlos.
- Cada mañana → recordatorio de posts sin aprobar que se publican en menos de 48 h.

Nada se publica sin aprobación: programar en Zoho Social solo ocurre al pulsar «Aprobar y programar».

    python worker.py                  # bucle continuo (comprueba cada 10 min)
    python worker.py --once           # una comprobación (para cron)
    python worker.py --force editorial|content
"""
import argparse
import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

from agent import state as st  # noqa: E402
from agent.editorial import auto_draft, month_label  # noqa: E402
from agent.notify import notify  # noqa: E402
from agent.pipeline import generate_week  # noqa: E402

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
LOG = ROOT / "editorial" / "worker_log.json"


def cfg() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def done(key: str) -> bool:
    return LOG.exists() and key in json.loads(LOG.read_text())


def mark(key: str):
    LOG.parent.mkdir(exist_ok=True)
    data = json.loads(LOG.read_text()) if LOG.exists() else {}
    data[key] = datetime.now().isoformat(timespec="minutes")
    LOG.write_text(json.dumps(data, indent=2))


def job_editorial(c: dict, now: datetime, force=False):
    months = []
    this = now.strftime("%Y-%m")
    nxt = (now.replace(day=1) + timedelta(days=32)).strftime("%Y-%m")
    from agent.editorial import available_slots
    if not any(not s_.get("puntual") for s_ in st.load_editorial(this)["slots"]) and len(available_slots(this, c)) >= 2:
        months.append(this)  # arranque: si el mes actual no tiene plan y aún quedan huecos, se prepara también
    if force or now.day >= c["automation"]["editorial_day"]:
        months.append(nxt)
    for m in months:
        if done(f"editorial:{m}") and not force:
            continue
        ed = auto_draft(m, c)
        mark(f"editorial:{m}")
        if ed:
            needs = ed["status"] == "pending"
            notify(f"Línea editorial de {month_label(m)} {'lista para aprobar' if needs else 'creada'}",
                   f"{ed['summary']}\n\n{len(ed['slots'])} posts planificados."
                   + ("\nRevísala y apruébala en «Línea editorial»." if needs else ""))


def job_content(c: dict, now: datetime, force=False):
    a = c["automation"]
    hh, mm = map(int, a["content_time"].split(":"))
    if not force and (DAYS[now.weekday()] != a["content_weekday"] or (now.hour, now.minute) < (hh, mm)):
        return
    week = st.week_of((now.date() + timedelta(days=7)).isoformat())
    if done(f"content:{week}") and not force:
        return
    state, why = generate_week(week, c)
    mark(f"content:{week}")
    if why == "ok":
        n = sum(p["status"] == "generated" for p in state["plan"])
        notify(f"{n} posts listos para aprobar ({st.week_label(week).lower()})",
               "El agente de contenido ha preparado los posts de la semana que viene. "
               "Revísalos en «Contenido»: cada uno se programa al pulsar «Aprobar y programar».")
    elif why == "sin_linea_editorial":
        notify(f"Sin contenido para la {st.week_label(week).lower()}", "La línea editorial de esas fechas no está aprobada. "
                                             "Apruébala y pulsa «Crear contenido ahora» en «Contenido».")


def job_reminders(c: dict, now: datetime):
    if now.hour < 9 or done(f"reminder:{now.date()}"):
        return
    soon = []
    for d in (now.date(), now.date() + timedelta(days=7)):
        s = st.load(st.week_of(d.isoformat()))
        for p in s["plan"]:
            when = datetime.fromisoformat(f"{p['date']}T{p['time']}").replace(tzinfo=now.tzinfo)
            if p.get("status") == "generated" and now < when < now + timedelta(hours=48):
                soon.append(f"- {p['date']} {p['time']} · {p['topic']}")
    mark(f"reminder:{now.date()}")
    if soon:
        notify("Posts pendientes de aprobar (próximas 48 h)",
               "Si no se aprueban, no se publican:\n" + "\n".join(sorted(set(soon))))


def job_backup(now: datetime, keep: int = 30):
    """Copia diaria comprimida de editorial/ y weeks/ en backups/ (guarda las últimas 30)."""
    if done(f"backup:{now.date()}"):
        return
    import shutil
    import tarfile
    dest = ROOT / "backups"
    dest.mkdir(exist_ok=True)
    with tarfile.open(dest / f"datos-{now:%Y-%m-%d}.tar.gz", "w:gz") as tar:
        for folder in ("editorial", "weeks", "context", "library"):
            if (ROOT / folder).exists():
                tar.add(ROOT / folder, arcname=folder)
    for old in sorted(dest.glob("datos-*.tar.gz"))[:-keep]:
        old.unlink()
    mark(f"backup:{now.date()}")


def tick(force: str | None = None):
    c = cfg()
    now = datetime.now(ZoneInfo(c["cadence"]["timezone"]))
    for name, fn in [("editorial", job_editorial), ("content", job_content)]:
        try:
            fn(c, now, force == name) if force in (None, name) else None
        except Exception as e:  # noqa: BLE001 — el worker no debe morir por un fallo puntual
            notify(f"Error en el trabajo «{name}»", repr(e))
    if not force:
        job_reminders(c, now)
        job_backup(now)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--force", choices=["editorial", "content"])
    a = ap.parse_args()
    if a.once or a.force:
        tick(a.force)
    else:
        while True:
            tick()
            time.sleep(600)