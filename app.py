"""App de Knossos: línea editorial (agente 1) y revisión de posts (agente 2).

    streamlit run app.py          (MOCK=1 streamlit run app.py para probar sin API)
El trabajo automático lo hace worker.py; aquí solo se conversa, se revisa y se aprueba.
"""
import os
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

from agent import library as L  # noqa: E402
from agent import state as S  # noqa: E402
from agent.editorial import _weeks_of as weeks_of_month  # noqa: E402
from agent.editorial import (add_adhoc, adhoc_chat, chat, load_adhoc, month_label, move_post, reset_adhoc,
                             save_adhoc, sync_slot, visible_messages)  # noqa: E402
from agent.pipeline import (OWN_MODES, apply_own_image, x_summary, build_item, dry_run_mode, generate_week, mark_changed,
                            pending_for_week, rerender, reschedule_item, save_own_image, schedule_item, unschedule_item)  # noqa: E402

st.set_page_config(page_title="Contenido · Knossos", page_icon=str(ROOT / "static" / "favicon.png"), layout="wide")
st.markdown("""<style>
  .block-container{padding-top:1.6rem;max-width:1400px}
  /* cabecera */
  .kn-head{display:flex;align-items:center;justify-content:space-between;gap:24px;padding:18px 24px;margin-bottom:10px;
           border:1px solid #2A2522;border-radius:14px;
           background:radial-gradient(ellipse 60% 140% at 100% 50%,rgba(233,67,7,.22),transparent 70%),#110F0E}
  .kn-head img{height:30px}
  .kn-head .sub{color:rgba(247,253,242,.65);font-size:.92rem;margin-top:6px}
  .kn-head .pill{border:1px solid rgba(233,67,7,.55);color:#F5A84A;border-radius:999px;padding:6px 14px;font-size:.82rem;
                 white-space:nowrap}
  /* pestañas */
  .stTabs [data-baseweb="tab-list"]{gap:4px;border-bottom:1px solid #2A2522}
  .stTabs [data-baseweb="tab"]{padding:10px 16px;border-radius:10px 10px 0 0}
  .stTabs [aria-selected="true"]{background:#171514}
  /* tarjetas y botones */
  div[data-testid="stVerticalBlockBorderWrapper"]{background:#110F0E}
  .stButton>button{font-weight:600}
  div[data-testid="stMetricValue"]{color:#F5A84A}
  img{border-radius:8px}
  /* todos los selectores de opciones como píldoras */
  [data-testid="stRadioGroup"]{gap:6px;flex-wrap:wrap}
  [data-testid="stRadioOption"]{background:#141211;border:1px solid #2A2522;border-radius:999px;padding:5px 14px;
      margin:0 !important;cursor:pointer}
  [data-testid="stRadioOption"]:hover{border-color:#5a4a42}
  [data-testid="stRadioOption"][data-selected="true"]{border-color:#E94307;background:rgba(233,67,7,.16)}
  [data-testid="stRadioOption"] > div > div:not([data-testid]){display:none}
  /* navegación principal un poco más grande */
  div[data-testid="stRadio"]:has([aria-label="Sección"]) [data-testid="stRadioOption"]{padding:8px 18px}
  div[data-testid="stRadio"]:has([aria-label="Sección"]) [data-testid="stRadioOption"] p{font-size:1rem;font-weight:600}
  /* calendario compacto */
  .cal-day{font-weight:700;font-size:.95rem;margin-bottom:2px}
  .cal-today{font-size:.7rem;font-weight:600;color:#0A0A0A;background:#E94307;border-radius:999px;padding:1px 7px;
             margin-left:4px;vertical-align:middle}
  [class*="st-key-cal-"], [class*="st-key-cal-"] > div, [class*="st-key-cal-"] button{width:100% !important}
  [class*="st-key-cal-"] button{min-height:0;padding:3px 8px;justify-content:flex-start;border-radius:8px}
  [class*="st-key-cal-"] button p{font-size:.76rem;white-space:normal;overflow:hidden;text-align:left;line-height:1.3;
      display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
  [class*="st-key-cal-"] button > div{overflow:hidden;width:100%}
  /* vista previa LinkedIn */
  .li{background:#fff;color:#1d1d1d;border-radius:10px;padding:14px 16px 10px;font-family:-apple-system,Segoe UI,
      Helvetica,Arial,sans-serif;font-size:14px;line-height:1.45;margin-bottom:6px}
  .li-h{display:flex;gap:10px;align-items:center;margin-bottom:10px}
  .li-h b{display:block;font-size:14px}
  .li-h span{color:#666;font-size:12px}
  .li-av{width:44px;height:44px;border-radius:6px;background:#030303;display:grid;place-items:center;overflow:hidden;flex:0 0 44px}
  .li-av img{width:40px;border-radius:0}
  .li-ini{border-radius:50%;background:#E94307;color:#fff;font-weight:700}
  .li-xav{border-radius:50%;color:#fff;font-size:22px}
  .li-t details summary{color:#666;cursor:pointer;list-style:none;display:inline}
  .li-t details[open] summary{display:none}
</style>""", unsafe_allow_html=True)
cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))

if os.getenv("APP_PASSWORD") and not st.session_state.get("ok"):
    if st.text_input("Contraseña", type="password") == os.getenv("APP_PASSWORD"):
        st.session_state.ok = True
        st.rerun()
    st.stop()

FORMAT_LABEL = {"text": "Solo texto", "insight": "Idea", "question": "Pregunta", "compare": "Antes / después",
                "steps": "Pasos", "carousel": "Carrusel", "stat": "Dato", "checklist": "Checklist",
                "myth": "Mito / realidad", "code": "Código", "event": "Evento", "case": "Caso de éxito"}
STATUS_LABEL = {"planned": "⏳ Pendiente de crear", "generated": "👀 Para aprobar", "approved": "⚠️ Aprobado, sin programar",
                "discarded": "🗑 Descartado", "scheduled": "📅 Programado"}
ED_STATUS = {"draft": "📝 Borrador", "pending": "👀 Pendiente de aprobar", "approved": "✅ Aprobada"}
FUNNEL = {"autoridad": "🧠 Autoridad", "prueba": "🏆 Prueba", "conversion": "🎯 Conversión"}
THEME_LABEL = {"dark": "Oscuro", "light": "Claro", "accent": "Color de marca"}
NET_LABEL = {"linkedinpage": "LinkedIn empresa", "linkedinprofile": "LinkedIn CEO", "twitter": "X",
             "facebookpage": "Facebook"}
DIA_ES = {"monday": "lunes", "tuesday": "martes", "wednesday": "miércoles", "thursday": "jueves", "friday": "viernes",
          "saturday": "sábado", "sunday": "domingo"}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def fecha(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{DIAS[x.weekday()]} {x:%d/%m}"


def lines(text: str) -> list[str]:
    return [x.strip() for x in text.splitlines() if x.strip()]


def image_editor(state: dict, p: dict, where: str = "rev"):
    """Formulario para cambiar a mano el texto y el estilo de la imagen y redibujarla sin IA.

    `where` distingue desde dónde se abre (revisión o calendario) para que las claves no se repitan."""
    v, fmt = p["post"]["visual"], p["format"]
    k = f"{where}-{state['week']}-{p['id']}-{p.get('version', 0)}"
    K = lambda name: f"{k}-{name}"  # noqa: E731  clave única por campo
    with st.expander("🖼 Editar imagen a mano"):
        with st.form(f"img-{k}"):
            new = dict(v)
            if fmt not in ("stat",):
                new["headline"] = st.text_input("Titular", v.get("headline", ""), key=K("h"))
            if fmt in ("insight", "question", "carousel", "code"):
                new["body"] = st.text_area("Frase de apoyo", v.get("body", ""), height=80, key=K("b"))
            if fmt == "steps":
                new["steps"] = lines(st.text_area("Pasos (uno por línea)", "\n".join(v.get("steps", [])), key=K("st")))
            if fmt == "checklist":
                new["items"] = lines(st.text_area("Puntos (uno por línea)", "\n".join(v.get("items", [])), key=K("it")))
            if fmt == "compare":
                new["before"] = lines(st.text_area("Hoy (uno por línea)", "\n".join(v.get("before", [])), key=K("bf")))
                new["after"] = lines(st.text_area("Con el proceso bien hecho (uno por línea)", "\n".join(v.get("after", [])), key=K("af")))
            if fmt == "myth":
                pairs = []
                for i, pr in enumerate(v.get("pairs", []) + [{"myth": "", "reality": ""}], start=1):
                    c1, c2 = st.columns(2)
                    m = c1.text_input(f"Mito {i}", pr["myth"], key=K(f"m{i}"))
                    r = c2.text_input(f"Realidad {i}", pr["reality"], key=K(f"r{i}"))
                    if m.strip():
                        pairs.append({"myth": m, "reality": r})
                new["pairs"] = pairs
            if fmt == "code":
                new["language"] = st.text_input("Lenguaje", v.get("language", "Deluge"), key=K("lang"))
                new["code"] = st.text_area("Código", v.get("code", ""), height=180, key=K("code"))
            if fmt == "event":
                ev = v.get("event", {})
                c1, c2 = st.columns(2)
                new["event"] = {"day": c1.text_input("Día", ev.get("day", ""), key=K("ed")),
                                "month": c2.text_input("Mes", ev.get("month", ""), key=K("em")),
                                "details": st.text_input("Hora · formato", ev.get("details", ""), key=K("edt")),
                                "cta": st.text_input("Botón", ev.get("cta", ""), key=K("ecta"))}
            if fmt == "case":
                cs = v.get("case", {})
                new["case"] = {"client": st.text_input("Cliente", cs.get("client", ""), key=K("cc")),
                               "challenge": st.text_input("Reto", cs.get("challenge", ""), key=K("ch")),
                               "solution": st.text_input("Solución", cs.get("solution", ""), key=K("cs")),
                               "result": st.text_input("Resultado", cs.get("result", ""), key=K("cr"))}
            if fmt == "stat":
                stat = v.get("stat", {})
                new["stat"] = {"value": st.text_input("Cifra", stat.get("value", ""), key=K("sv")),
                               "label": st.text_input("Explicación", stat.get("label", ""), key=K("sl")),
                               "source": st.text_input("Fuente", stat.get("source", ""), key=K("ss"))}
            if fmt == "carousel":
                slides = []
                for i, sl in enumerate(v.get("slides", []) + [{"title": "", "body": ""}], start=1):
                    c1, c2 = st.columns([1, 2])
                    t = c1.text_input(f"Slide {i + 1} · título", sl["title"], key=K(f"t{i}"))
                    b = c2.text_input(f"Slide {i + 1} · texto", sl["body"], key=K(f"s{i}"))
                    if t.strip():
                        slides.append({"title": t, "body": b})
                new["slides"] = slides
                new["cta"] = st.text_input("Última slide", v.get("cta", ""), key=K("cta"))
            theme = st.selectbox("Estilo", list(THEME_LABEL), index=list(THEME_LABEL).index(p.get("theme", "dark")),
                                 format_func=THEME_LABEL.get, key=K("th"))
            if fmt in ("carousel", "myth"):
                st.caption("Para quitar una fila deja su primer campo vacío; la última fila vacía sirve para añadir una nueva.")
            if st.form_submit_button("Guardar y redibujar"):
                p["post"]["visual"], p["theme"] = new, theme
                with st.spinner("Redibujando…"):
                    rerender(state, cfg, p)
                S.save(state)
                flash("✔ Imagen redibujada")
                st.rerun()


def show_editorial(ed: dict):
    stg = ed.get("strategy") or {}
    if stg:
        with st.expander("🧠 Estrategia del mes (razonamiento del director editorial)", expanded=False):
            for key, label in [("diagnosis", "Diagnóstico"), ("goal", "Objetivo"), ("audience_insight", "Cliente ideal este mes"),
                               ("narrative", "Narrativa"), ("research", "Investigación"), ("self_review", "Autocrítica")]:
                if stg.get(key):
                    st.markdown(f"**{label}.** {stg[key]}")
            if stg.get("key_messages"):
                st.markdown("**Mensajes clave:** " + " · ".join(stg["key_messages"]))
    st.markdown(f"> {ed['summary']}")
    for c in ed["campaigns"]:
        st.markdown(f"**Campaña · {c['name']}** — {c['goal']}" + (f" · {c.get('service')}" if c.get("service") else ""))
    focus = {w["week"]: w["focus"] for w in ed["weeks"]}
    current = None
    for s_ in ed["slots"]:
        wk = S.week_of(s_["date"])
        if wk != current:
            current = wk
            st.markdown(f"#### {S.week_label(wk)} · {focus.get(wk, '')}")
        icon = "📝" if s_["format"] == "text" else "🖼"
        st.markdown(f"`{s_['id'][-2:]}` **{fecha(s_['date'])} {s_['time']}** · {icon} {FORMAT_LABEL[s_['format']]} · "
                    f"{FUNNEL.get(s_['funnel_stage'], '')}{' · 👤 CEO' if s_.get('ceo') else ''}  \n{s_['topic']}  \n"
                    f"<small>{s_.get('angle', '')} · CTA: {s_.get('cta', '')}"
                    + (f"<br>💡 {s_['rationale']}" if s_.get("rationale") else "") + "</small>", unsafe_allow_html=True)


COLS = ["id", "date", "time", "format", "funnel_stage", "ceo", "pillar", "campaign", "topic", "angle", "cta", "rationale"]


def edit_editorial(ed: dict):
    """Edición manual del plan: resumen, foco semanal y tabla de posts (añadir, cambiar, borrar filas)."""
    summary = st.text_area("Resumen de la línea editorial", ed["summary"], height=100, key=f"sum-{ed['month']}")
    focus = {w["week"]: w["focus"] for w in ed["weeks"]}
    weeks = sorted({S.week_of(s_["date"]) for s_ in ed["slots"]} | set(focus))
    new_focus = {w: st.text_input(f"Foco de la {S.week_label(w).lower()}", focus.get(w, ""), key=f"f-{ed['month']}-{w}") for w in weeks}
    df = pd.DataFrame([{c: s_.get(c, "") for c in COLS} for s_ in ed["slots"]], columns=COLS)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df["ceo"] = df["ceo"].astype(bool)
    st.caption("Añade filas al final, bórralas seleccionándolas, o cambia cualquier celda.")
    edited = st.data_editor(
        df, num_rows="dynamic", width="stretch", hide_index=True, key=f"tbl-{ed['month']}",
        column_config={
            "id": st.column_config.TextColumn("ID", disabled=True, width="small"),
            "date": st.column_config.DateColumn("Fecha", format="DD/MM/YYYY", required=True),
            "time": st.column_config.TextColumn("Hora", default="09:30", width="small"),
            "format": st.column_config.SelectboxColumn("Formato", options=list(FORMAT_LABEL), default="insight", required=True),
            "funnel_stage": st.column_config.SelectboxColumn("Embudo", options=list(FUNNEL), default="autoridad", required=True),
            "ceo": st.column_config.CheckboxColumn("CEO", default=True),
            "pillar": "Pilar", "campaign": "Campaña", "topic": st.column_config.TextColumn("Tema", width="large"),
            "angle": st.column_config.TextColumn("Brief", width="large"), "cta": "CTA",
            "rationale": st.column_config.TextColumn("Por qué", width="medium")})
    st.caption("Si cambias el tema, formato, brief o CTA de un post ya creado, se reescribe y vuelve a pedir aprobación. "
               "Si solo cambias la fecha u hora, se mueve sin reescribir.")
    if st.button("💾 Guardar cambios", type="primary", key=f"save-{ed['month']}"):
        old = {s_["id"]: s_ for s_ in ed["slots"]}
        n = max([int(i[-2:]) for i in old] or [0])
        kept, notes = [], []
        for r in edited.to_dict("records"):
            r = {k: ("" if (isinstance(v, float) and pd.isna(v)) or v is None else v) for k, v in r.items()}
            if not r["topic"] or not r["date"]:
                continue
            r["date"] = r["date"].isoformat() if hasattr(r["date"], "isoformat") else str(r["date"])
            r["ceo"] = bool(r["ceo"])
            if r["id"] in old:
                o = old[r["id"]]
                slot = {**o, **{k: r[k] for k in COLS}}
                brief = any(str(o.get(k, "")) != str(slot.get(k, "")) for k in ("topic", "format", "angle", "cta", "funnel_stage", "pillar"))
                note = sync_slot(slot, cfg, o["date"],
                                 "El equipo ha cambiado el brief a mano. Reescribe el post para ajustarlo." if brief else None)
            else:
                n += 1
                slot = {**{k: r[k] for k in COLS}, "id": f"{ed['month']}-{n:02d}"}
                note = ""
            if note:
                notes.append(f"{slot['id']}:{note}")
            kept.append(slot)
        for gone in set(old) - {s_["id"] for s_ in kept}:
            sync_slot(old[gone], cfg, remove=True)
        ed["slots"] = sorted(kept, key=lambda x: (x["date"], x["time"]))
        ed["summary"] = summary
        ed["weeks"] = [{"week": w, "focus": f} for w, f in new_focus.items()]
        last = ed["messages"][-1] if ed["messages"] else None
        if last is None or last["role"] == "assistant":
            ed["messages"].append({"role": "user", "content": "[Nota automática] El equipo ha editado la línea editorial a mano. "
                                                             "Respeta estos cambios en adelante."})
            ed["messages"].append({"role": "assistant", "content": [{"type": "text", "text": "Entendido, mantengo los cambios manuales."}]})
        S.save_editorial(ed)
        st.success("Guardado." + (" " + " ".join(notes) if notes else ""))
        st.rerun()


def context_tab():
    st.markdown("Lo que escribas aquí lo leen **los dos agentes** cada vez que planifican o redactan. "
                "Si hay contradicciones, manda lo más específico: semana > mes > general.")
    general = st.text_area("🌐 Contexto general (siempre)", S.load_context("general"), height=180,
                           placeholder="Ej.: Este trimestre la prioridad es Marketing Crew IA. Nuestro diferencial es que "
                                       "implantamos y además acompañamos. No hablamos de competidores.")
    if st.button("Guardar contexto general"):
        S.save_context("general", general)
        st.success("Guardado.")
    st.divider()
    refs = st.text_area("📚 Ejemplos y referencias (posts que os gustan, textos escritos por el CEO, competidores a superar)",
                        S.load_context("ejemplos"), height=180,
                        placeholder="Pega aquí 3-5 posts de LinkedIn que os parezcan buenos (vuestros o de otros) y, si podéis, "
                                    "algún texto escrito por el CEO. Los agentes los usan como listón de calidad y tono, sin copiarlos.")
    if st.button("Guardar ejemplos"):
        S.save_context("ejemplos", refs)
        st.success("Guardado.")
    st.divider()
    months = [(today.replace(day=1) + timedelta(days=32 * i)).replace(day=1).strftime("%Y-%m") for i in range(6)]
    m = st.selectbox("🗓 Contexto de un mes", months, format_func=month_label)
    mtxt = st.text_area(f"Contexto de {month_label(m)}", S.load_context(m), height=150, key=f"ctx-{m}",
                        placeholder="Ej.: En diciembre menciona el webinar del día 12 y el caso de Fertilitas. "
                                    "Del 22 al 31 solo un post por semana.")
    if st.button("Guardar contexto del mes"):
        S.save_context(m, mtxt)
        st.success("Guardado. Si la línea editorial de ese mes ya existe, pídele al director que la ajuste.")
    st.divider()
    wks = [S.week_of((today + timedelta(days=7 * i)).isoformat()) for i in range(13)]
    w = st.selectbox("📅 Contexto de una semana", wks,
                     format_func=lambda x: S.week_label(x) + (" (esta semana)" if x == wks[0] else ""))
    wtxt = st.text_area(f"Contexto de la {S.week_label(w).lower()}", S.load_context(w), height=120, key=f"ctx-{w}",
                        placeholder="Ej.: Esta semana estamos en el evento de Zoho en Madrid: un post en directo el miércoles.")
    if st.button("Guardar contexto de la semana"):
        S.save_context(w, wtxt)
        st.success("Guardado. Se usa al planificar y al redactar los posts de esa semana.")


# ---------------------------------------------------------------- calendario
CAL_STATUS = {"plan": ("⚪", "Planificado"), "planned": ("⚪", "Pendiente de crear"), "generated": ("🟡", "Para aprobar"),
              "approved": ("🟠", "Aprobado, sin programar"), "scheduled": ("🟢", "Programado"),
              "published": ("✅", "Publicado"), "dirty": ("🔁", "Cambios sin reprogramar"), "discarded": ("⛔", "Descartado")}


def _status_of(p: dict) -> str:
    if p.get("status") == "scheduled":
        if p.get("dirty"):
            return "dirty"
        when = datetime.fromisoformat(f"{p['date']}T{p['time']}")
        return "published" if when < datetime.now() else "scheduled"
    return p.get("status", "planned")


def month_entries(month: str) -> list[dict]:
    """Todo lo que hay en un mes: posts creados (semanas) y huecos del plan aún sin crear. Una entrada por cuenta."""
    y, m = map(int, month.split("-"))
    first = date(y, m, 1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    weeks, d = [], first
    while d <= last:
        if S.week_of(d.isoformat()) not in weeks:
            weeks.append(S.week_of(d.isoformat()))
        d += timedelta(days=1)
    items = {}
    for w in weeks:
        for p in S.load(w)["plan"]:
            if p["date"].startswith(month):
                items[p["id"]] = (w, p)
    for f in S.EDITORIAL.glob("20*.json"):  # huecos del plan de cualquier mes cuya fecha caiga en este
        ed = S.load_editorial(f.stem)
        for sl in ed["slots"]:
            if sl["date"].startswith(month) and sl["id"] not in items:
                items[sl["id"]] = (S.week_of(sl["date"]), {**sl, "status": "plan" if ed["status"] != "approved" else "planned"})
    offset = cfg.get("ceo", {}).get("offset_minutes", 150)
    out = []
    for w, p in items.values():
        out.append({"week": w, "p": p, "who": "Empresa", "date": p["date"], "time": p["time"]})
        if cfg.get("ceo", {}).get("enabled") and p.get("ceo"):
            t = datetime.fromisoformat(f"{p['date']}T{p['time']}") + timedelta(minutes=offset)
            out.append({"week": w, "p": p, "who": "CEO", "date": t.date().isoformat(), "time": t.strftime("%H:%M")})
    return sorted(out, key=lambda e: (e["date"], e["time"]))


def _close_post():
    st.session_state.pop("open_post", None)


@st.dialog("Post", width="large", on_dismiss=_close_post)
def post_dialog(week: str, pid: str):
    state = S.load(week)
    p = next((x for x in state["plan"] if x["id"] == pid), None)
    if p is None or not p.get("post"):  # aún sin contenido: solo está planificado
        ed = S.load_editorial(pid[:7])
        sl = p or next((x for x in ed["slots"] if x["id"] == pid), None)
        if not sl:
            st.write("Este post ya no existe.")
            _close_post()
            return
        st.markdown(f"**{fecha(sl['date'])} {sl['time']}** · {FORMAT_LABEL[sl['format']]} · {FUNNEL.get(sl.get('funnel_stage'), '')}"
                    + (" · ✨ puntual" if sl.get("puntual") else ""))
        st.markdown(f"### {sl['topic']}")
        st.caption(f"{sl.get('angle', '')} · CTA: {sl.get('cta', '')}")
        st.info("Este post está planificado pero todavía no tiene contenido.")
        if p is None and ed["status"] != "approved" and not sl.get("puntual"):
            st.caption("La línea editorial de este mes no está aprobada todavía.")
        elif st.button("✍️ Crear este post ahora", type="primary", key=f"dmk{pid}"):
            with st.spinner("Creando…"):
                if p is not None:
                    ok = ai_call(build_item, state, cfg, p)
                    if ok:
                        S.save(state)
                else:
                    ok = ai_call(generate_week, week, cfg, None, {pid})
            if ok:
                flash("✔ Post creado")
                st.rerun()
        return

    status = _status_of(p)
    icon, label = CAL_STATUS[status]
    st.markdown(f"**{fecha(p['date'])} {p['time']}** · {FORMAT_LABEL[p['format']]} · {icon} {label}")
    st.markdown(f"### {p['topic']}")
    for line in p.get("schedule_log", []):
        st.caption(line)
    pv_nets = [n for n in [n for n in (p.get("networks") or cfg["channels"]) if n in cfg["channels"]] if n in p["post"]["copy"]]
    if p.get("ceo") and "linkedinprofile" in p["post"]["copy"]:
        pv_nets.insert(1, "linkedinprofile")
    pv_col, _ = st.columns([3, 2])
    with pv_col:
        st.caption("Vista previa (con lo último guardado)")
        for net, t in zip(pv_nets, st.tabs([NET_LABEL[n] for n in pv_nets])):
            with t:
                linkedin_preview(p, net, state, "cal")
    if p.get("pdf") and Path(p["pdf"]).exists():
        st.download_button("📄 Carrusel en PDF", Path(p["pdf"]).read_bytes(), file_name=f"knossos-{p['date']}.pdf",
                           mime="application/pdf", key=f"dpdf{pid}")
    if status == "published":
        st.success("Ya publicado: no se puede editar desde aquí.")
        for net, txt in p["post"]["copy"].items():
            st.markdown(f"**{NET_LABEL.get(net, net)}**")
            st.text(txt)
        return
    was_scheduled = p.get("status") == "scheduled"

    c1, c2 = st.columns(2)
    new_d = c1.date_input("Fecha", date.fromisoformat(p["date"]), format="DD/MM/YYYY", key=f"dd{pid}")
    new_t = c2.time_input("Hora", dtime.fromisoformat(p["time"]), step=900, key=f"dt{pid}")
    ceo_on = st.toggle("Publicar también en el LinkedIn del CEO", value=bool(p.get("ceo")), key=f"dceo{pid}") \
        if "linkedinprofile" in p["post"]["copy"] else False
    nets = [n for n in [n for n in (p.get("networks") or cfg["channels"]) if n in cfg["channels"]] if n in p["post"]["copy"]]
    if ceo_on:
        nets.insert(1, "linkedinprofile")
    edits = {}
    for net, t in zip(nets, st.tabs([NET_LABEL[n] for n in nets])):
        with t:
            edits[net] = st.text_area("Texto", p["post"]["copy"][net], height=200, key=f"dtx{pid}-{p.get('version', 0)}-{net}",
                                      label_visibility="collapsed")
            st.caption(f"{len(edits[net])} caracteres")

    own_image_editor(week, state, p, where="cal")
    if p.get("images") and p["format"] != "text" and (p.get("own") or {}).get("mode") != "replace":
        image_editor(state, p, where="cal")

    st.divider()
    b1, b2, b3 = st.columns(3)
    save_label = "💾 Guardar y reprogramar" if was_scheduled else "💾 Guardar cambios"
    if b1.button(save_label, type="primary", key=f"dsave{pid}"):
        changed = any(edits[n] != p["post"]["copy"][n] for n in edits) or bool(ceo_on) != bool(p.get("ceo"))
        for n, txt in edits.items():
            p["post"]["copy"][n] = txt
        p["ceo"] = bool(ceo_on)
        S.save(state)
        nd, nt = new_d.isoformat(), new_t.strftime("%H:%M")
        if (nd, nt) != (p["date"], p["time"]):
            state, p = move_post(pid, nd, nt, cfg)
            changed = True
        if p and was_scheduled and (changed or p.get("dirty")):
            with st.spinner("Cancelando el anterior y reprogramando en Zoho…"):
                reschedule_item(state, cfg, p)
            flash("✔ Guardado y reprogramado" if p.get("status") == "scheduled" else "⚠️ Guardado, pero no se pudo reprogramar")
        elif p and changed and not was_scheduled:
            mark_changed(p)
            S.save(state)
            flash("✔ Cambios guardados")
        else:
            flash("Sin cambios")
        st.rerun()
    if not was_scheduled and p["status"] != "discarded" and b2.button("✅ Aprobar y programar", key=f"dok{pid}"):
        with st.spinner("Programando…"):
            schedule_item(state, cfg, p)
        flash("✔ Programado" if p.get("status") == "scheduled" else "✖ No se pudo programar: mira el detalle")
        st.rerun()
    if was_scheduled and p.get("dirty") and b2.button("🔁 Reprogramar con la imagen nueva", key=f"dre{pid}"):
        with st.spinner("Reprogramando…"):
            reschedule_item(state, cfg, p)
        flash("✔ Reprogramado" if not p.get("dirty") else "⚠️ No se pudo reprogramar")
        st.rerun()
    if p["status"] != "discarded" and b3.button("🗑 Cancelar y descartar" if was_scheduled else "🗑 Descartar", key=f"ddel{pid}"):
        errs = unschedule_item(state, cfg, p) if was_scheduled else []
        if not errs:
            p["status"] = "discarded"
            S.save(state)
            flash("Descartado")
            st.rerun()
        for e in errs:
            st.error(e)
    with st.popover("✏️ Pedir cambios a la IA"):
        fb = st.text_area("¿Qué cambio?", key=f"dfb{pid}")
        if st.button("Reescribir", key=f"drw{pid}") and fb:
            with st.spinner("Reescribiendo…"):
                ok = ai_call(build_item, state, cfg, p, fb)
                if ok and was_scheduled:
                    p["status"], p["dirty"] = "scheduled", True
            if ok:
                S.save(state)
                flash("✔ Reescrito")
                st.rerun()
    if was_scheduled:
        st.caption("Está programado en Zoho Social. Al guardar se cancela el post anterior y se programa la versión nueva "
                   "(también el del CEO).")


def calendar_tab():
    months = sorted({f.stem for f in S.EDITORIAL.glob("20*.json")} | {today.strftime("%Y-%m"),
                    (today.replace(day=1) + timedelta(days=32)).strftime("%Y-%m")})
    c1, c2, c3 = st.columns([2, 2, 1])
    month = c1.selectbox("Mes", months, index=months.index(today.strftime("%Y-%m")), format_func=month_label, key="calm")
    who = c2.radio("Cuentas", ["Todas", "Empresa", "CEO"], horizontal=True, key="calwho")
    view = c3.radio("Vista", ["Mes", "Lista"], horizontal=True, key="calview")
    st.caption("  ".join(f"{i} {t}" for i, t in CAL_STATUS.values()))
    entries = [e for e in month_entries(month) if who == "Todas" or e["who"] == who]
    by_day = {}
    for e in entries:
        by_day.setdefault(e["date"], []).append(e)
    if view == "Lista":  # cómoda en el móvil
        if not entries:
            st.info("No hay posts este mes.")
        for dstr in sorted(by_day):
            st.markdown(f"##### {fecha(dstr)}" + (" · hoy" if dstr == today.isoformat() else ""))
            for e in by_day[dstr]:
                p = e["p"]
                icon, label = CAL_STATUS[_status_of(p)]
                with st.container(border=True):
                    a, b = st.columns([1, 5])
                    if p.get("images") and e["who"] == "Empresa":
                        a.image(p["images"][0], width="stretch")
                    who_icon = ("👤 CEO" if e["who"] == "CEO" else "🏢 Empresa") + (" · ✨" if p.get("puntual") else "")
                    b.markdown(f"**{e['time']}** · {who_icon} · {icon} {label}  \n{p['topic']}")
                    if b.button("Abrir", key=f"lst-{e['who']}-{p['id']}"):
                        st.session_state.open_post = (e["week"], p["id"])
        return
    y, m = map(int, month.split("-"))
    first = date(y, m, 1)
    start = first - timedelta(days=first.weekday())
    head = st.columns(7, gap="small")
    for i, dname in enumerate(["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]):
        head[i].markdown(f"**{dname}**")
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    d = start
    while d <= last:
        # todas las casillas de la semana con la misma altura (según el día con más posts)
        n_max = max(len(by_day.get((d + timedelta(days=i)).isoformat(), [])) for i in range(7))
        height = 62 + 56 * max(n_max, 1)
        cols = st.columns(7, gap="small")
        for i in range(7):
            day = d + timedelta(days=i)
            with cols[i].container(border=True, height=height):
                fade = "" if day.month == m else "opacity:.35;"
                today_tag = " <span class='cal-today'>hoy</span>" if day == today else ""
                st.markdown(f"<div class='cal-day' style='{fade}'>{day.day}{today_tag}</div>", unsafe_allow_html=True)
                for e in by_day.get(day.isoformat(), []):
                    p = e["p"]
                    icon, label = CAL_STATUS[_status_of(p)]
                    who_icon = ("👤" if e["who"] == "CEO" else "🏢") + ("✨" if p.get("puntual") else "")
                    if st.button(f"{icon} {e['time']} {who_icon} {p['topic']}", key=f"cal-{e['who']}-{p['id']}",
                                 help=f"{label} · {'CEO' if e['who'] == 'CEO' else 'Empresa'} · {p['topic']}",
                                 width="stretch"):
                        st.session_state.open_post = (e["week"], p["id"])
        d += timedelta(days=7)
    st.caption("Pasa el ratón por un post para ver el título completo. Las miniaturas están en la vista «Lista».")

def ai_call(fn, *args, **kwargs) -> bool:
    """Ejecuta una llamada a la IA y, si falla, muestra un mensaje claro en vez de un error técnico."""
    try:
        fn(*args, **kwargs)
        return True
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "credit balance" in msg:
            st.error("💳 Sin saldo en la cuenta de Claude. Recarga créditos en console.anthropic.com → Plans & Billing "
                     "y vuelve a pulsar el botón: lo que ya estaba hecho se conserva.")
        elif "authentication" in msg or "x-api-key" in msg:
            st.error("🔑 La clave de Claude (ANTHROPIC_API_KEY en .env) no es válida.")
        elif "overloaded" in msg or "529" in msg or "rate_limit" in msg:
            st.error("⏳ Claude está saturado o se ha alcanzado el límite de uso. Espera un minuto y vuelve a intentarlo.")
        elif "web_search" in msg:
            st.error("🔎 La búsqueda web no está activada en la Claude Console. Actívala o pon web_search: false en config.yaml.")
        else:
            st.error(f"No se ha podido completar: {msg[:300]}")
        return False


def puntual_tab():
    st.markdown("¿Ha surgido una idea, una noticia o algo que queréis contar ya? Cuéntaselo al agente: lo encaja en el "
                "calendario sin pisar lo que hay, lo crea y lo puedes programar desde aquí.")
    ad = load_adhoc()
    if ad["messages"] and st.button("🧹 Empezar otra conversación", key="adreset"):
        reset_adhoc()
        st.rerun()
    for role, text in visible_messages(ad):
        st.chat_message(role).markdown(text)
    if prompt := st.chat_input("Ej.: «Quiero un post sobre la nueva función de IA de Zoho, para esta semana, que salga también Ignacio»",
                               key="adhoc_in"):
        st.chat_message("user").markdown(prompt)
        with st.spinner("Pensando…"):
            ok = ai_call(adhoc_chat, prompt, cfg)
        if ok:
            st.rerun()

    d = ad.get("draft")
    if d:
        with st.container(border=True):
            st.markdown("**Propuesta** (puedes retocarla aquí antes de añadirla)")
            with st.form("adhoc_form"):
                c1, c2, c3 = st.columns(3)
                fdate = c1.date_input("Fecha", date.fromisoformat(d["date"]), format="DD/MM/YYYY")
                ftime = c2.time_input("Hora", dtime.fromisoformat(d["time"]), step=900)
                fceo = c3.checkbox("También en el LinkedIn del CEO", value=bool(d.get("ceo")))
                c4, c5 = st.columns(2)
                ffmt = c4.selectbox("Formato", list(FORMAT_LABEL), index=list(FORMAT_LABEL).index(d["format"]),
                                    format_func=FORMAT_LABEL.get)
                ffun = c5.selectbox("Embudo", list(FUNNEL), index=list(FUNNEL).index(d.get("funnel_stage", "autoridad")),
                                    format_func=FUNNEL.get)
                ftopic = st.text_input("Tema", d["topic"])
                fangle = st.text_area("Brief", d.get("angle", ""), height=100)
                fcta = st.text_input("Llamada a la acción", d.get("cta", ""))
                go = st.form_submit_button("➕ Añadir al calendario y crear el post", type="primary")
            if go:
                d.update(date=fdate.isoformat(), time=ftime.strftime("%H:%M"), ceo=fceo, format=ffmt, funnel_stage=ffun,
                         topic=ftopic, angle=fangle, cta=fcta)
                week, pid = add_adhoc(d, cfg)
                ad["draft"] = None
                save_adhoc(ad)
                state = S.load(week)
                item = next(x for x in state["plan"] if x["id"] == pid)
                with st.spinner("Creando el post…"):
                    ok = ai_call(build_item, state, cfg, item)
                S.save(state)
                if ok:
                    st.rerun()

    st.divider()
    st.markdown("**Posts puntuales previstos**")
    found = False
    for i in range(0, 10):
        week = S.week_of((today + timedelta(days=7 * i)).isoformat())
        state = S.load(week)
        for p in state["plan"]:
            if not p.get("puntual") or p["date"] < today.isoformat():
                continue
            found = True
            status = _status_of(p)
            icon, label = CAL_STATUS[status]
            with st.container(border=True):
                c1, c2 = st.columns([1, 4])
                if p.get("images"):
                    c1.image(p["images"][0], width="stretch")
                c2.markdown(f"**{fecha(p['date'])} {p['time']}** · {FORMAT_LABEL[p['format']]} · {icon} {label}"
                            f"{' · 👤 CEO' if p.get('ceo') else ''}  \n{p['topic']}")
                b1, b2 = c2.columns(2)
                if p["status"] == "planned":
                    if b1.button("Crear el post", key=f"adc{p['id']}", type="primary"):
                        with st.spinner("Creando…"):
                            ok = ai_call(build_item, state, cfg, p)
                        S.save(state)
                        if ok:
                            st.rerun()
                    continue
                if b1.button("✏️ Ver y editar", key=f"ade{p['id']}"):
                    st.session_state.open_post = (week, p["id"])
                if p["status"] in ("generated", "approved") and b2.button("✅ Aprobar y programar", key=f"ado{p['id']}",
                                                                         type="primary"):
                    p["approved_via"] = "puntual"
                    with st.spinner("Programando…"):
                        schedule_item(state, cfg, p)
                    st.rerun()
                for line in p.get("schedule_log", []):
                    c2.caption(line)
    if not found:
        st.caption("Todavía no hay posts puntuales.")


def library_tab():
    st.markdown("La memoria de empresa que consultan los agentes al planificar y al escribir. "
                "🟢 se puede citar · 🟡 inspira pero nunca se menciona · 🔴 no lo usan los agentes.")
    docs = L.load_index()
    c = st.columns(5)
    c[0].metric("Documentos", len(docs))
    c[1].metric("En uso", len(L.usable_docs()))
    c[2].metric("🟢 Públicos", sum(d["use"] == "publico" and d["status"] == "activo" for d in docs))
    c[3].metric("🟡 Internos", sum(d["use"] == "interno" and d["status"] == "activo" for d in docs))
    c[4].metric("Ya no en la web", sum(d["status"] == "no_en_web" for d in docs))

    a1, a2 = st.columns(2)
    with a1.container(border=True):
        st.markdown("**➕ Añadir documentos**")
        files = st.file_uploader("PDF, Word, texto o Markdown", type=["pdf", "docx", "txt", "md"],
                                 accept_multiple_files=True, key="libup")
        pasted_title = st.text_input("…o pega un texto: título", key="libpt")
        pasted = st.text_area("Texto", height=120, key="libtx",
                              placeholder="Notas de una reunión, preguntas de un cliente, un texto de Ignacio…")
        t1, t2 = st.columns(2)
        dtype = t1.selectbox("Tipo", list(L.TYPES), format_func=L.TYPES.get, key="libtype")
        use = t2.selectbox("Uso", list(L.USES), format_func=L.USES.get, key="libuse")
        if st.button("Añadir a la biblioteca", type="primary", key="libadd"):
            items = [(f.name.rsplit(".", 1)[0], L.extract_text(f.name, f.getvalue()), f.name) for f in (files or [])]
            if pasted.strip():
                items.append((pasted_title or "Texto pegado", pasted, ""))
            if not items:
                st.warning("Sube un archivo o pega un texto.")
            for title, text, fname in items:
                with st.spinner(f"Procesando «{title}»…"):
                    try:
                        doc, warn = L.add_document(cfg, title, text, dtype, use, filename=fname)
                    except Exception as e:  # noqa: BLE001
                        doc, warn = None, f"No se pudo procesar: {str(e)[:200]}"
                if doc:
                    st.success(f"Añadido: {doc['title']}")
                else:
                    st.warning(f"«{title}»: {warn}")
    with a2.container(border=True):
        st.markdown("**🌐 Web de Knossos**")
        st.caption("Importa servicios, soluciones, casos y blog. Si la vuelves a importar, actualiza lo que ha cambiado y "
                   "añade lo nuevo; nunca duplica. Lo que desaparezca de la web se marca, no se borra. Las páginas legales "
                   "y los listados no se importan (lista en config.yaml → library → exclude). La primera vez tarda unos minutos.")
        if st.button("Importar / actualizar web", key="libweb"):
            bar = st.progress(0.0, "Leyendo la web…")
            try:
                r = L.import_website(cfg, lambda i, n, t: bar.progress(min(i / max(n, 1), 1.0), t[:80]))
                st.success(f"Nuevos: {r['nuevos']} · Actualizados: {r['actualizados']} · Sin cambios: {r['sin_cambios']} · "
                           f"Ya no están en la web: {r['no_en_web']}" + (f" · Quitados por excluidos: {r['excluidos']}" if r["excluidos"] else "")
                           + (f" · Errores: {r['errores']}" if r["errores"] else ""))
                if r.get("resumen_fallido"):
                    st.warning(f"{r['resumen_fallido']} documentos se han guardado sin resumen de IA (se usa el principio "
                               f"del texto). Motivo: {r['motivo']}. Vuelve a importar más tarde y se completarán.")
            except Exception as e:  # noqa: BLE001
                st.error(f"No se pudo importar: {str(e)[:300]}")

    st.divider()
    f1, f2, f3, f4 = st.columns([2, 1, 1, 1])
    q = f1.text_input("Buscar por título", key="libq")
    ft = f2.selectbox("Tipo", ["(todos)"] + list(L.TYPES), format_func=lambda x: L.TYPES.get(x, x), key="libft")
    fu = f3.selectbox("Uso", ["(todos)"] + list(L.USES), format_func=lambda x: L.USES.get(x, x).split(" (")[0] if x in L.USES else x,
                      key="libfu")
    fs = f4.selectbox("Estado", ["(todos)", "activo", "archivado", "no_en_web"], key="libfs")
    shown = [d for d in L.load_index()
             if (not q or q.lower() in d["title"].lower()) and (ft == "(todos)" or d["type"] == ft)
             and (fu == "(todos)" or d["use"] == fu) and (fs == "(todos)" or d["status"] == fs)]
    st.caption(f"{len(shown)} documentos")
    status_icon = {"activo": "", "archivado": " · 📦 archivado", "no_en_web": " · ⚠️ ya no está en la web"}
    for d in sorted(shown, key=lambda x: (x["type"], x["title"])):
        icon = {"publico": "🟢", "interno": "🟡", "confidencial": "🔴"}[d["use"]]
        with st.expander(f"{icon} {d['title']} · {L.TYPES.get(d['type'], d['type'])}{status_icon.get(d['status'], '')}"):
            if d.get("url"):
                st.caption(f"Web: {d['url']}")
            elif d.get("filename"):
                st.caption(f"Archivo: {d['filename']}")
            st.caption(f"Añadido {d['added']} · actualizado {d['updated']} · {d['chars']:,} caracteres".replace(",", "."))
            k = d["id"]
            summ = st.text_area("Resumen (es lo que ven los agentes para decidir si lo leen)", d.get("summary", ""),
                                height=90, key=f"ls{k}")
            g1, g2, g3 = st.columns(3)
            nt = g1.selectbox("Tipo", list(L.TYPES), index=list(L.TYPES).index(d["type"]), format_func=L.TYPES.get, key=f"lt{k}")
            nu = g2.selectbox("Uso", list(L.USES), index=list(L.USES).index(d["use"]), format_func=L.USES.get, key=f"lu{k}")
            states = ["activo", "archivado"] + (["no_en_web"] if d["status"] == "no_en_web" else [])
            ns = g3.selectbox("Estado", states, index=states.index(d["status"]), key=f"le{k}")
            if st.toggle("Ver texto", key=f"lv{k}"):
                st.text_area("Texto", L.read_text(k)[:8000], height=260, disabled=True, key=f"lx{k}")
            b1, b2 = st.columns(2)
            if b1.button("Guardar", key=f"lg{k}"):
                L.update(k, summary=summ, type=nt, use=nu, status=ns)
                st.rerun()
            if (d["source"] != "web" or d["status"] == "no_en_web") and b2.button("🗑 Eliminar", key=f"ld{k}"):
                L.delete(k)
                st.rerun()


def offers_tab():
    st.markdown("Lo que los agentes pueden pedir al lector al final de cada post y los únicos datos y cifras que pueden "
                "usar. **Los agentes nunca inventan ofertas, enlaces ni cifras fuera de estas listas.**")
    with st.container(border=True):
        st.markdown("**🎯 Ofertas y llamadas a la acción**")
        st.caption("Activa o desactiva sin borrar · añade filas al final · para borrar, selecciona la fila y pulsa la papelera. "
                   "Copia la URL exacta (por ejemplo la de reservas de Zoho Bookings).")
        df = pd.DataFrame(S.load_offers(cfg), columns=["active", "name", "url", "stage", "notes"])
        ed = st.data_editor(df, num_rows="dynamic", hide_index=True, width="stretch", key="offers_tbl",
                            column_config={
                                "active": st.column_config.CheckboxColumn("Activa", default=True, width="small"),
                                "name": st.column_config.TextColumn("Oferta (lo que se le pide al lector)", width="large",
                                                                    required=True),
                                "url": st.column_config.LinkColumn("URL (opcional)", width="large"),
                                "stage": st.column_config.SelectboxColumn("Etapa", options=list(S.STAGES),
                                                                          default="conversion", required=True),
                                "notes": st.column_config.TextColumn("Cuándo usarla (opcional)", width="medium")})
        if st.button("💾 Guardar ofertas", type="primary", key="offers_save"):
            rows = []
            for r in ed.to_dict("records"):
                r = {k: ("" if v is None or (isinstance(v, float) and pd.isna(v)) else v) for k, v in r.items()}
                if str(r["name"]).strip():
                    rows.append({"active": bool(r["active"]), "name": str(r["name"]).strip(), "url": str(r["url"]).strip(),
                                 "stage": r["stage"] or "cualquiera", "notes": str(r["notes"]).strip()})
            bad = [r["name"] for r in rows if r["url"] and not r["url"].startswith(("http://", "https://"))]
            if bad:
                st.error("Estas URLs tienen que empezar por https:// : " + ", ".join(bad))
            else:
                S.save_offers(rows)
                flash(f"✔ {sum(r['active'] for r in rows)} ofertas activas guardadas")
                st.rerun()
    with st.container(border=True):
        st.markdown("**📊 Datos y cifras verificados**")
        st.caption("Única fuente de cifras para los posts (casos, resultados, años de experiencia…). Indica la fuente entre "
                   "paréntesis. Si un dato deja de ser válido, desactívalo.")
        df2 = pd.DataFrame(S.load_facts_rows(cfg), columns=["active", "text"])
        ed2 = st.data_editor(df2, num_rows="dynamic", hide_index=True, width="stretch", key="facts_tbl",
                             column_config={"active": st.column_config.CheckboxColumn("Activo", default=True, width="small"),
                                            "text": st.column_config.TextColumn("Dato (con su fuente)", width="large",
                                                                                required=True)})
        if st.button("💾 Guardar datos", type="primary", key="facts_save"):
            rows = [{"active": bool(r["active"]), "text": str(r["text"]).strip()} for r in ed2.to_dict("records")
                    if r.get("text") is not None and not (isinstance(r["text"], float)) and str(r["text"]).strip()]
            S.save_facts(rows)
            flash(f"✔ {sum(r['active'] for r in rows)} datos activos guardados")
            st.rerun()


today = date.today()
NAV = ["📅 Calendario", "📝 Contenido", "🧭 Planificación", "📚 Conocimiento", "🗂 Historial"]
PLAN_SUB = ["🧭 Línea editorial", "✨ Post puntual"]
KNOW_SUB = ["📌 Contexto", "🎯 Ofertas y datos", "📚 Biblioteca"]


def flash(msg: str):
    """Mensaje breve que se muestra tras recargar la página."""
    st.session_state.setdefault("_flash", []).append(msg)


def go(tab: str, **extra):
    """Callback de los botones «Ir»: cambia de sección (y de semana, mes…)."""
    st.session_state.nav = tab
    for k, v in extra.items():
        st.session_state[k] = v


def content_weeks() -> list[str]:
    return [S.week_of((today + timedelta(days=7 * i)).isoformat()) for i in range(4)]


# ---------------------------------------------------------------- pendientes
def inbox_items() -> list[tuple[str, str, dict]]:
    items = []
    nxt = (today.replace(day=1) + timedelta(days=32)).strftime("%Y-%m")
    for m in (today.strftime("%Y-%m"), nxt):
        ed = S.load_editorial(m)
        if ed["slots"] and ed["status"] != "approved":
            items.append(("🧭", f"La línea editorial de **{month_label(m)}** está pendiente de aprobar",
                          {"tab": "🧭 Planificación", "plan_sub": PLAN_SUB[0], "ed_month_pick": m}))
    for i, w in enumerate(content_weeks()):
        plan = S.load(w)["plan"]
        n_gen = sum(p.get("status") == "generated" for p in plan)
        n_app = sum(p.get("status") == "approved" for p in plan)
        n_dirty = sum(bool(p.get("dirty")) for p in plan)
        n_pend = len(pending_for_week(w)) if i <= 1 else 0
        label = S.week_label(w).lower()
        if n_gen:
            items.append(("🟡", f"**{n_gen}** post{'s' if n_gen > 1 else ''} para aprobar · {label}",
                          {"tab": "📝 Contenido", "content_week": w}))
        if n_app:
            items.append(("🟠", f"**{n_app}** aprobado{'s' if n_app > 1 else ''} sin programar (revisa el error) · {label}",
                          {"tab": "📝 Contenido", "content_week": w}))
        if n_dirty:
            items.append(("🔁", f"**{n_dirty}** con cambios sin reprogramar · {label}", {"tab": "📝 Contenido", "content_week": w}))
        if n_pend:
            items.append(("✍️", f"**{n_pend}** post{'s' if n_pend > 1 else ''} por crear · {label}",
                          {"tab": "📝 Contenido", "content_week": w}))
    gone = sum(d["status"] == "no_en_web" for d in L.load_index())
    if gone:
        items.append(("⚠️", f"**{gone}** documento{'s' if gone > 1 else ''} de la biblioteca ya no están en la web",
                      {"tab": "📚 Conocimiento", "know_sub": KNOW_SUB[2]}))
    return items


def inbox():
    items = inbox_items()
    with st.container(border=True):
        if not items:
            st.markdown("✅ **Todo al día.** No hay nada pendiente de tu parte.")
            return
        st.markdown(f"**Pendientes ({len(items)})**")
        for i, (icon, text, target) in enumerate(items):
            c1, c2 = st.columns([6, 1])
            c1.markdown(f"{icon} {text}")
            extra = {k: v for k, v in target.items() if k != "tab"}
            c2.button("Ir →", key=f"inbox{i}", on_click=go, args=(target["tab"],), kwargs=extra, width="stretch")


# ---------------------------------------------------------------- vista previa LinkedIn
_LOGO_SMALL = None


def _logo_small() -> str:
    global _LOGO_SMALL
    if _LOGO_SMALL is None:
        import base64
        _LOGO_SMALL = base64.b64encode((ROOT / "static" / "logo.png").read_bytes()).decode()
    return _LOGO_SMALL


def linkedin_preview(p: dict, net: str, state: dict | None = None, where: str = "rev"):
    """Cómo se verá en el feed: el texto se corta en «…ver más» como en LinkedIn."""
    import html as _h
    text = p["post"]["copy"].get(net, "")
    cut = 210
    lines = text.split("\n")
    first = "\n".join(lines[:3])
    if len(first) > cut:
        first = first[:cut].rsplit(" ", 1)[0]
    rest = text[len(first):]
    if net == "twitter":  # X: texto completo, sin «ver más», con contador de 280
        n = len(text)
        warn = f"<span style='color:#c0392b'> · {n}/280: demasiado largo</span>" if n > 280 else f" · {n}/280"
        st.markdown(f"""<div class="li li-x"><div class="li-h"><div class="li-av li-xav">X</div><div><b>{_h.escape(cfg['brand']['name'])}</b>
<span>{_h.escape(cfg['brand'].get('handle', ''))} · {fecha(p['date'])} {p['time']}{warn}</span></div></div>
<div class="li-t">{_h.escape(text).replace(chr(10), "<br>")}</div></div>""", unsafe_allow_html=True)
        if p.get("x_image") and Path(p["x_image"]).exists():
            st.image(p["x_image"], width="stretch")
            st.caption("En X va esta imagen resumen del carrusel (X solo admite 4 imágenes por post).")
            if state is not None and (p.get("status") != "scheduled" or where == "cal"):
                x_image_editor(state, p, where)
        elif p.get("images"):
            imgs = p["images"][:4]
            cols = st.columns(min(len(imgs), 2))
            for i, f in enumerate(imgs):
                cols[i % len(cols)].image(f, width="stretch")
        return
    if net == "linkedinprofile":
        name = cfg.get("ceo", {}).get("name") or "CEO"
        initials = "".join(w[0] for w in name.split()[:2]).upper()
        avatar = f'<div class="li-av li-ini">{initials}</div>'
        sub = cfg.get("ceo", {}).get("role", "")
    else:
        name, sub = cfg["brand"]["name"], "Empresa"
        avatar = f'<div class="li-av"><img src="data:image/png;base64,{_logo_small()}"></div>'
    body = _h.escape(first).replace("\n", "<br>")
    more = (f'<details><summary>…ver más</summary>{_h.escape(rest).replace(chr(10), "<br>")}</details>'
            if rest.strip() else "")
    st.markdown(f"""<div class="li"><div class="li-h">{avatar}<div><b>{_h.escape(name)}</b>
<span>{_h.escape(sub)} · {fecha(p['date'])} {p['time']}</span></div></div>
<div class="li-t">{body}{more}</div></div>""", unsafe_allow_html=True)
    if len(p.get("images", [])) == 1:
        st.image(p["images"][0], width="stretch")
    elif p.get("images"):  # carrusel: todas las imágenes en rejilla
        st.caption(f"Carrusel de {len(p['images'])} imágenes")
        for row in range(0, len(p["images"]), 3):
            cols = st.columns(3)
            for col, f in zip(cols, p["images"][row:row + 3]):
                col.image(f, width="stretch")


def x_image_editor(state: dict, p: dict, where: str = "rev"):
    """Cambiar a mano los textos de la imagen resumen de X y redibujarla."""
    if state is None:
        return
    base = p.get("x_visual") or {"headline": p["post"]["visual"].get("headline", ""),
                                 "slides": p["post"]["visual"].get("slides", [])}
    k = f"x-{where}-{state['week']}-{p['id']}-{p.get('version', 0)}"
    with st.expander("✏️ Editar el texto de la imagen de X"):
        with st.form(k, border=False):
            tag = st.text_input("Línea de arriba", base.get("tag") or f"Carrusel · {len(base.get('slides', []))} claves",
                                key=f"{k}-tag")
            head = st.text_input("Titular", base.get("headline", ""), key=f"{k}-h")
            items = st.text_area("Puntos de la lista (uno por línea, máx. 6)",
                                 "\n".join(sl["title"] for sl in base.get("slides", [])), height=150, key=f"{k}-it")
            more = st.text_input("Línea final", base.get("more") or "El carrusel completo, en nuestro LinkedIn",
                                 key=f"{k}-m")
            go = st.form_submit_button("Guardar y redibujar la imagen de X", type="primary")
        if go:
            p["x_visual"] = {"tag": tag, "headline": head, "more": more,
                             "slides": [{"title": t} for t in lines(items)][:6]}
            with st.spinner("Redibujando…"):
                x_summary(state, cfg, p)
            mark_changed(p)
            S.save(state)
            flash("✔ Imagen de X redibujada")
            st.rerun()


def own_image_editor(week: str, state: dict, p: dict, where: str = "rev"):
    """Añadir o cambiar por una imagen propia (p. ej. una captura de pantalla), también en posts de solo texto."""
    own = p.get("own") or {}
    label = ("📎 Añadir una imagen (captura, foto…)" if not p.get("images") else "📎 Usar una imagen propia (captura, foto…)")
    with st.expander(label + (" · ✔ añadida" if own.get("path") else "")):
        k = f"{where}-{week}-{p['id']}-{p.get('version', 0)}"
        with st.form(f"own-{k}", border=False):
            up = st.file_uploader("Imagen (PNG, JPG o WEBP)", type=["png", "jpg", "jpeg", "webp"], key=f"ownup-{k}")
            modes = list(OWN_MODES)
            mode = st.radio("Cómo usarla", modes, index=modes.index(own.get("mode", "frame")), format_func=OWN_MODES.get,
                            key=f"ownmode-{k}")
            c1, c2 = st.columns(2)
            head = c1.text_input("Titular encima (solo enmarcada)",
                                 own.get("headline") or p["post"]["visual"].get("headline") or p["topic"], key=f"ownh-{k}")
            cap = c2.text_input("Frase de apoyo (opcional, solo enmarcada)", own.get("caption", ""), key=f"ownc-{k}")
            desc = st.text_input("¿Qué se ve en la imagen? (la IA lo usa si le pides reescribir el texto)",
                                 own.get("description", ""), key=f"ownd-{k}",
                                 placeholder="Ej.: el panel de Zoho CRM con el agente creando la tarea automáticamente")
            themes = list(THEME_LABEL)
            theme = st.selectbox("Fondo (solo enmarcada)", themes, index=themes.index(p.get("theme") or "dark"),
                                 format_func=THEME_LABEL.get, key=f"ownt-{k}")
            go = st.form_submit_button("Aplicar imagen", type="primary")
        if go:
            if not up and not own.get("path"):
                st.warning("Sube primero una imagen.")
            else:
                path = save_own_image(state, p, up.name, up.getvalue()) if up else own["path"]
                p["own"] = {"path": path, "mode": mode, "headline": head, "caption": cap, "description": desc}
                if mode == "frame":
                    p["theme"] = theme
                p["version"] = (p.get("version") or 0) + 1
                with st.spinner("Preparando la imagen…"):
                    apply_own_image(state, cfg, p)
                    x_summary(state, cfg, p)
                mark_changed(p)
                S.save(state)
                flash("✔ Imagen añadida al post")
                st.rerun()
        if own.get("path") and st.button("Quitar imagen propia", key=f"ownrm-{k}"):
            p.pop("own", None)
            with st.spinner("Volviendo a la imagen del agente…"):
                rerender(state, cfg, p)
            S.save(state)
            flash("Imagen propia quitada")
            st.rerun()


# ---------------------------------------------------------------- tarjeta de post
def post_card(week: str, state: dict, p: dict):
    status = p["status"]
    locked = status == "scheduled"
    with st.container(border=True):
        badge = ""
        if p.get("puntual"):
            badge = " · ✨ Post puntual" + (" (aprobado desde «Post puntual»)" if p.get("approved_via") == "puntual" else "")
        icon, label = CAL_STATUS[_status_of(p)]
        st.markdown(f"**{fecha(p['date'])} {p['time']}** · {FORMAT_LABEL[p['format']]} · "
                    f"{FUNNEL.get(p.get('funnel_stage'), '')} · {icon} {label}{badge}  \n{p['topic']}")
        left, right = st.columns([5, 6], gap="large")
        nets = [n for n in [n for n in (p.get("networks") or cfg["channels"]) if n in cfg["channels"]] if n in p["post"]["copy"]]
        if p.get("ceo") and "linkedinprofile" in p["post"]["copy"]:
            nets.insert(1, "linkedinprofile")
        def _preview():  # se pinta al final, para que refleje los cambios recién guardados
            with left:
                for net, t in zip(nets, st.tabs([NET_LABEL[n] for n in nets])):
                    with t:
                        linkedin_preview(p, net, state, "rev")

        with right:
            rv = p["post"].get("review")
            if rv:
                sc = rv.get("scores", {})
                st.caption(f"📝 Editor jefe: {rv.get('note', '')}  \n" + " · ".join(f"{k} {v}/5" for k, v in sc.items()))
            for line in p.get("schedule_log", []):
                st.caption(line)
            if p.get("pdf") and Path(p["pdf"]).exists():
                st.download_button("📄 Carrusel en PDF (documento de LinkedIn)", Path(p["pdf"]).read_bytes(),
                                   file_name=f"knossos-{p['date']}.pdf", mime="application/pdf",
                                   key=f"pdf{week}-{p['id']}-{p.get('version', 0)}")
            if locked:
                if _status_of(p) != "published":
                    st.caption("Programado en Zoho. Para cambiar el texto (de cualquier red) o la imagen, pulsa «Editar y reprogramar».")
                if _status_of(p) != "published" and st.button("✏️ Editar y reprogramar", key=f"edrev{week}-{p['id']}"):
                    st.session_state.open_post = (week, p["id"])
                _preview()
                return
            if cfg.get("ceo", {}).get("enabled") and "linkedinprofile" in p["post"]["copy"]:
                on = st.toggle("Publicar también en el LinkedIn del CEO", value=bool(p.get("ceo")), key=f"ceo{week}-{p['id']}")
                if on != bool(p.get("ceo")):
                    p["ceo"] = on
                    S.save(state)
                    st.rerun()
            with st.expander("✏️ Editar texto"):
                all_nets = [n for n in [n for n in (p.get("networks") or cfg["channels"]) if n in cfg["channels"]] if n in p["post"]["copy"]] + \
                    (["linkedinprofile"] if "linkedinprofile" in p["post"]["copy"] else [])
                with st.form(f"txt-{week}-{p['id']}-{p.get('version', 0)}", border=False):
                    edits = {}
                    for net, t in zip(all_nets, st.tabs([NET_LABEL[n] for n in all_nets])):
                        with t:
                            edits[net] = st.text_area("Texto", p["post"]["copy"][net], height=240,
                                                      key=f"{week}-{p['id']}-{p.get('version', 0)}-{net}",
                                                      label_visibility="collapsed")
                            st.caption(f"{len(p['post']['copy'][net])} caracteres guardados")
                    if st.form_submit_button("💾 Guardar texto", type="primary"):
                        changed = [n for n, t in edits.items() if t != p["post"]["copy"][n]]
                        for n in changed:
                            p["post"]["copy"][n] = edits[n]
                        if changed:
                            S.save(state)
                            flash("✔ Texto guardado")
                        st.rerun()
            own_image_editor(week, state, p)
            if p.get("images") and p["format"] != "text" and (p.get("own") or {}).get("mode") != "replace":
                image_editor(state, p)
            c1, c2, c3 = st.columns(3)
            if c1.button("✅ Aprobar y programar", key=f"ok{p['id']}", type="primary", width="stretch"):
                with st.spinner("Programando en Zoho Social…"):
                    log = schedule_item(state, cfg, p)
                flash("✔ Programado" if p["status"] == "scheduled" else "✖ No se pudo programar: mira el detalle")
                st.rerun()
            with c2.popover("✏️ Pedir cambios", width="stretch"):
                fb = st.text_area("¿Qué cambio?", key=f"fb{p['id']}", placeholder="Más corto, empieza con una pregunta…")
                if st.button("Reescribir", key=f"re{p['id']}") and fb:
                    with st.spinner("Reescribiendo…"):
                        ok = ai_call(build_item, state, cfg, p, fb)
                    if ok:
                        S.save(state)
                        flash("✔ Reescrito")
                        st.rerun()
            if status != "discarded" and c3.button("🗑 Descartar", key=f"del{p['id']}", width="stretch"):
                p["status"] = "discarded"
                S.save(state)
                flash("Descartado")
                st.rerun()
        _preview()


# ---------------------------------------------------------------- pestañas
def content_tab():
    weeks = content_weeks()
    if st.session_state.get("content_week") not in weeks:
        st.session_state.content_week = weeks[1]
    week = st.radio("Semana", weeks, key="content_week", horizontal=True,
                    format_func=lambda w: S.week_label(w) + {weeks[0]: " (actual)", weeks[1]: " (siguiente)"}.get(w, ""))
    state = S.load(week)

    pend = pending_for_week(week)
    if pend:
        with st.container(border=True):
            day = DIA_ES.get(cfg["automation"]["content_weekday"], cfg["automation"]["content_weekday"])
            st.markdown(f"**✍️ Por crear ({len(pend)})**")
            st.caption(f"Elige los que quieras crear ahora. Los que no, se crean solos el {day} de la semana anterior "
                       f"a las {cfg['automation']['content_time']}.")
            picked = []
            for s_ in pend:
                lab = (f"{fecha(s_['date'])} {s_['time']} · {FORMAT_LABEL[s_['format']]} · {s_['topic']}"
                       + (" · ✨ puntual" if s_.get("puntual") else ""))
                if st.checkbox(lab, value=True, key=f"pick-{week}-{s_['id']}"):
                    picked.append(s_["id"])
            if st.button(f"Crear {len(picked)} post{'s' if len(picked) != 1 else ''}", type="primary", disabled=not picked,
                         key=f"create-{week}"):
                bar = st.progress(0.0)
                ok = ai_call(generate_week, week, cfg, lambda n, t, it: bar.progress(n / t, f"Creando: {it['topic']}"),
                             set(picked))
                if ok:
                    flash(f"✔ {len(picked)} creado{'s' if len(picked) != 1 else ''}")
                    st.rerun()

    posts = [p for p in state["plan"] if p.get("post")]
    ready = [p for p in posts if p["status"] == "generated"]
    if len(ready) > 1:
        with st.container(border=True):
            c1, c2 = st.columns([3, 2])
            sure = c1.checkbox(f"He revisado los {len(ready)} posts pendientes de esta semana", key=f"bulk-{week}")
            if c2.button(f"✅ Aprobar y programar los {len(ready)}", type="primary", disabled=not sure,
                         key=f"bulkgo-{week}", width="stretch"):
                with st.spinner("Programando…"):
                    for p in ready:
                        schedule_item(state, cfg, p)
                okn = sum(p["status"] == "scheduled" for p in ready)
                flash(f"✔ {okn} de {len(ready)} programados")
                st.rerun()
    if not posts and not pend:
        _, missing = S.approved_slots_for_week(week)
        st.info("No hay posts para esta semana." + (" Falta aprobar la línea editorial (Planificación)." if missing else ""))
    for p in posts:
        post_card(week, state, p)


def editorial_tab():
    base = today.replace(day=1)
    months = [(base + timedelta(days=32 * i)).replace(day=1).strftime("%Y-%m") for i in range(6)]
    near, far = months[:2], months[2:]
    FAR = "📆 Más adelante"
    if st.session_state.get("ed_month_pick") not in near + [FAR]:
        st.session_state.ed_month_pick = near[1] if today.day >= cfg["automation"]["editorial_day"] else near[0]
    c1, c2 = st.columns([3, 2])
    pick = c1.radio("Mes", near + [FAR], key="ed_month_pick", horizontal=True,
                    format_func=lambda m: m if m == FAR else month_label(m))
    month = c2.selectbox("Mes", far, format_func=month_label, key="ed_month_far") if pick == FAR else pick
    ed = S.load_editorial(month)

    # alcance: todo el mes o una semana concreta
    from agent.editorial import available_slots
    with_slots = sorted({S.week_of(x.split(" ")[0]) for x in available_slots(month, cfg)})
    weeks = with_slots or weeks_of_month(month)  # solo semanas con días de publicación dentro del mes
    s1, s2 = st.columns([3, 2])
    scope = s1.radio("Qué quieres planificar", ["Todo el mes", "Una semana"], key=f"scope-{month}", horizontal=True)
    week = s2.selectbox("Semana", weeks, format_func=S.week_label, key=f"scopewk-{month}") if scope == "Una semana" else None

    st.markdown(f"**Estado:** {ED_STATUS[ed['status']]}")
    if ed["summary"] or ed["slots"]:
        editing = st.toggle("✏️ Editar a mano", key=f"edit-{month}")
        if editing:
            edit_editorial(ed)
        else:
            show_editorial(ed)
        if ed["status"] != "approved" and st.button("✅ Aprobar línea editorial", type="primary"):
            ed["status"] = "approved"
            S.save_editorial(ed)
            flash("✔ Línea editorial aprobada")
            st.rerun()
    else:
        st.info(f"Aún no hay nada planificado para {month_label(month)}. Pídeselo al director editorial (todo el mes o una "
                "semana). Antes, si quieres, añade contexto en «Conocimiento».")

    # botón rápido según el alcance
    if week:
        quick, msg = f"🗓 Planificar la {S.week_label(week).lower()}", \
            f"Planifica solo la {S.week_label(week).lower()} ({week}). No toques el resto del mes."
    else:
        quick, msg = (f"🗓 Planificar {month_label(month)} completo", f"Prepara la línea editorial de {month_label(month)}.") \
            if not ed["slots"] else (None, None)
    if quick and st.button(quick, key=f"quick-{month}-{week}"):
        with st.spinner("El director editorial está pensando… (puede tardar unos minutos)"):
            ok = ai_call(chat, msg, ed, cfg)
        if ok:
            st.rerun()

    st.divider()
    st.markdown("**Chat con el director editorial**" + (f" · solo la {S.week_label(week).lower()}" if week else ""))
    for role, text in visible_messages(ed):
        st.chat_message(role).markdown(text)
    if prompt := st.chat_input("Ej.: «Este mes queremos empujar Marketing Crew IA» · «Mueve el 05 al viernes»", key="edchat"):
        if week:
            prompt = f"[Solo la {S.week_label(week).lower()} ({week}); no toques el resto del mes] {prompt}"
        st.chat_message("user").markdown(prompt)
        with st.spinner("Pensando…"):
            ok = ai_call(chat, prompt, ed, cfg)
        if ok:
            st.rerun()


def history_tab():
    months = sorted([f.stem for f in S.EDITORIAL.glob("20*.json")], reverse=True)
    weeks_all = sorted([d.name for d in S.WEEKS.glob("20*-W*") if (d / "state.json").exists()], reverse=True)
    if not months and not weeks_all:
        st.write("Todavía no hay historial.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Líneas editoriales**")
        for m in months:
            e = S.load_editorial(m)
            with st.expander(f"{month_label(m)} · {ED_STATUS[e['status']]} · {len(e['slots'])} posts"):
                st.markdown(e["summary"] or "_(sin resumen)_")
                for c in e["campaigns"]:
                    st.markdown(f"- Campaña **{c['name']}**: {c['goal']}")
                for s_ in e["slots"]:
                    st.markdown(f"- {fecha(s_['date'])} · {FORMAT_LABEL[s_['format']]} · {s_['topic']}")
    with c2:
        st.markdown("**Semanas**")
        for w in weeks_all:
            ws = S.load(w)
            counts = {}
            for p in ws["plan"]:
                counts[p["status"]] = counts.get(p["status"], 0) + 1
            resumen = " · ".join(f"{STATUS_LABEL[k]} {v}" for k, v in counts.items())
            with st.expander(f"{S.week_label(w)} · {resumen}"):
                for p in ws["plan"]:
                    st.markdown(f"**{fecha(p['date'])} {p['time']}** · {STATUS_LABEL[p['status']]}  \n{p['topic']}")
                    if p.get("images"):
                        st.image(p["images"][0], width=160)


# ---------------------------------------------------------------- página
for _m in st.session_state.pop("_flash", []):
    st.toast(_m)

_mode = "🧪 Modo simulación: no se publica nada" if dry_run_mode() else "🟢 Conectado a Zoho Social"
st.markdown(f"""<div class="kn-head"><div><img src="data:image/png;base64,{_logo_small()}">
<div class="sub">Contenido para LinkedIn · línea editorial, creación y programación</div></div>
<div class="pill">{_mode}</div></div>""", unsafe_allow_html=True)

if st.session_state.get("nav") not in NAV:
    st.session_state.nav = NAV[0]
tab = st.radio("Sección", NAV, key="nav", horizontal=True, label_visibility="collapsed")

if tab == "📅 Calendario":
    inbox()
    calendar_tab()
elif tab == "📝 Contenido":
    content_tab()
elif tab == "🧭 Planificación":
    if st.session_state.get("plan_sub") not in PLAN_SUB:
        st.session_state.plan_sub = PLAN_SUB[0]
    sub = st.radio("Planificación", PLAN_SUB, key="plan_sub", horizontal=True, label_visibility="collapsed")
    if sub == PLAN_SUB[0]:
        editorial_tab()
    else:
        puntual_tab()
elif tab == "📚 Conocimiento":
    if st.session_state.get("know_sub") not in KNOW_SUB:
        st.session_state.know_sub = KNOW_SUB[0]
    sub = st.radio("Conocimiento", KNOW_SUB, key="know_sub", horizontal=True, label_visibility="collapsed")
    if sub == KNOW_SUB[0]:
        context_tab()
    elif sub == KNOW_SUB[1]:
        offers_tab()
    else:
        library_tab()
else:
    history_tab()

# la ficha de un post sigue abierta tras guardar, redibujar o programar (hasta que la cierres)
if st.session_state.get("open_post"):
    post_dialog(*st.session_state.open_post)