"""Biblioteca de Knossos: la «memoria de empresa» que consultan los agentes.

library/index.json        índice (metadatos + resumen de cada documento)
library/docs/<id>.md      texto limpio de cada documento

Uso de cada documento:
  publico      se puede citar en los posts (cliente, cifras, detalles)
  interno      inspira y da criterio, pero NUNCA se menciona (ni cliente, ni cifra, ni detalle identificable)
  confidencial no lo ven los agentes
Estado: activo | archivado | no_en_web (la página ya no existe en la web; no se borra sola)
"""
import hashlib
import io
import json
import os
import re
import uuid
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "library"
DOCS = LIB / "docs"
INDEX = LIB / "index.json"

TYPES = {"caso": "Caso de éxito", "servicio": "Servicio / solución", "faq": "Preguntas y objeciones de clientes",
         "voz_ceo": "Voz del CEO", "tecnico": "Técnico / aprendizajes", "sector": "Sector / mercado",
         "blog": "Post del blog", "empresa": "Sobre Knossos", "otro": "Otro"}
USES = {"publico": "🟢 Público (se puede citar)", "interno": "🟡 Interno (inspira, no se menciona)",
        "confidencial": "🔴 Confidencial (no lo usan los agentes)"}
MAX_DOC_CHARS = 60000   # tope de texto guardado por documento
READ_CHARS = 14000      # tope de texto que recibe el agente por documento consultado


# ------------------------------------------------------------------ almacenamiento
def load_index() -> list[dict]:
    return json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else []


def save_index(docs: list[dict]):
    LIB.mkdir(exist_ok=True)
    INDEX.write_text(json.dumps(docs, ensure_ascii=False, indent=2), encoding="utf-8")


def read_text(doc_id: str) -> str:
    f = DOCS / f"{doc_id}.md"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def _write_text(doc_id: str, text: str):
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / f"{doc_id}.md").write_text(text, encoding="utf-8")


def _hash(text: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", text).strip().lower().encode()).hexdigest()[:16]


def get(doc_id: str) -> dict | None:
    return next((d for d in load_index() if d["id"] == doc_id), None)


def update(doc_id: str, **fields):
    docs = load_index()
    for d in docs:
        if d["id"] == doc_id:
            d.update(fields)
            d["updated"] = date.today().isoformat()
    save_index(docs)


def delete(doc_id: str):
    save_index([d for d in load_index() if d["id"] != doc_id])
    f = DOCS / f"{doc_id}.md"
    if f.exists():
        f.unlink()


# ------------------------------------------------------------------ resúmenes
def summarize(cfg: dict, title: str, text: str) -> str:
    """Resumen corto que va en el índice: es lo que ven los agentes para decidir qué leer."""
    if os.getenv("MOCK") or not text.strip():
        return re.sub(r"\s+", " ", text)[:220] + ("…" if len(text) > 220 else "")
    from agent.llm import create

    cfg2 = {**cfg, "quality": {**cfg.get("quality", {}), "library_effort": cfg.get("quality", {}).get("library_effort", "low")}}
    resp = create(cfg2, "library", max_tokens=4000, system=(
        "Resumes documentos para el índice de la biblioteca de marketing de una consultora. En 2-3 frases en español "
        "di de qué trata y qué datos útiles para contenido contiene (clientes, cifras, ejemplos, objeciones, opiniones). "
        "Sin adornos."), messages=[{"role": "user", "content": f"Título: {title}\n\n{text[:20000]}"}])
    return "".join(b.text for b in resp.content if b.type == "text").strip()


# ------------------------------------------------------------------ alta manual
def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        return "\n\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    if name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        return "\n".join(p.text for p in d.paragraphs)
    return data.decode("utf-8", errors="ignore")


def add_document(cfg: dict, title: str, text: str, doc_type: str, use: str, source: str = "manual",
                 filename: str = "", url: str = "") -> tuple[dict | None, str]:
    """Añade un documento. Devuelve (documento, aviso). Si ya existe el mismo contenido, no lo duplica."""
    text = text.strip()[:MAX_DOC_CHARS]
    if len(text) < 40:
        return None, "El documento está vacío o no se ha podido leer el texto."
    h = _hash(text)
    dup = next((d for d in load_index() if d.get("hash") == h), None)
    if dup:
        return None, f"Ya está en la biblioteca: «{dup['title']}». No se ha duplicado."
    doc = {"id": uuid.uuid4().hex[:10], "title": title.strip() or filename or "Sin título", "type": doc_type, "use": use,
           "source": source, "filename": filename, "url": url, "status": "activo", "hash": h, "chars": len(text),
           "added": date.today().isoformat(), "updated": date.today().isoformat()}
    _write_text(doc["id"], text)
    doc["summary"] = summarize(cfg, doc["title"], text)
    save_index(load_index() + [doc])
    return doc, ""


# ------------------------------------------------------------------ importador web
def _sitemap_urls(sitemap: str) -> list[str]:
    xml = requests.get(sitemap, timeout=30).text
    return re.findall(r"<loc>([^<]+)</loc>", xml)


def _guess_type(url: str) -> str:
    if "historias-de-exito/" in url and not url.rstrip("/").endswith("historias-de-exito"):
        return "caso"
    if "/servicios" in url or "/soluciones" in url:
        return "servicio"
    if "sobre-knossos" in url or url.rstrip("/").count("/") <= 2:
        return "empresa"
    return "blog"


def _page_texts(urls: list[str], progress=None) -> dict[str, tuple[str, str]]:
    """Descarga las páginas (en paralelo) y quita el texto repetido en todas (menús, pie, avisos de cookies)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    from bs4 import BeautifulSoup

    def fetch(u):
        html = requests.get(u, timeout=30).text
        soup = BeautifulSoup(html, "html.parser")
        title = soup.find("h1") or soup.find("title")
        title = title.get_text(" ", strip=True) if title else ""
        if not title or title.startswith("http"):
            t2 = soup.find("title")
            title = t2.get_text(" ", strip=True) if t2 else u.rstrip("/").split("/")[-1].replace("-", " ").capitalize()
        title = re.sub(r"\s*[-–|]\s*Knossos Consulting\s*$", "", title).strip() or title
        for t in soup(["script", "style", "noscript", "svg", "header", "footer", "nav", "form"]):
            t.decompose()
        lines = [re.sub(r"\s+", " ", x).strip() for x in soup.get_text("\n").split("\n")]
        return title, [x for x in lines if len(x) > 2]

    raw, counts = {}, {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(fetch, u): u for u in urls}
        for i, f in enumerate(as_completed(futs), start=1):
            u = futs[f]
            if progress:
                progress(i, len(urls), f"Descargando {i}/{len(urls)}")
            try:
                raw[u] = f.result()
            except Exception:  # noqa: BLE001 — una página caída no debe parar la importación
                continue
    for _, lines in raw.values():
        for x in set(lines):
            counts[x] = counts.get(x, 0) + 1
    limit = max(4, len(raw) // 3)
    out = {}
    for u in urls:
        if u not in raw:
            continue
        title, lines = raw[u]
        seen, keep = set(), []
        for x in lines:
            if counts[x] < limit and x not in seen:
                seen.add(x)
                keep.append(x)
        out[u] = (title, "\n".join(keep))
    return out


DEFAULT_EXCLUDE = ["/legal/", "aviso-legal", "politica-privacidad", "privacidad", "cookies", "terminos", "condiciones",
                   "gracias", "thank-you", "/blog/$", "/soluciones/$", "/historias-de-exito/$", "/tag/", "/category/",
                   "/author/"]


def excluded(url: str, cfg: dict) -> bool:
    """Páginas que no aportan nada a los agentes (legales, listados, etiquetas…). Ampliable en config.yaml."""
    pats = cfg.get("library", {}).get("exclude", DEFAULT_EXCLUDE)
    path = url.split("knossosconsulting.com", 1)[-1] or "/"
    return any(re.search(p if p.endswith("$") else re.escape(p), path) for p in pats)


def import_website(cfg: dict, progress=None) -> dict:
    """Importa o actualiza las páginas de la web. Nunca duplica: cada URL es un único documento.

    Las páginas excluidas (aviso legal, cookies…) no se importan y, si ya estaban, se quitan de la biblioteca."""
    sitemaps = cfg.get("library", {}).get("web_sitemaps", [])
    urls = []
    for sm in sitemaps:
        try:
            urls += _sitemap_urls(sm)
        except requests.RequestException:
            pass
    urls = [u for u in dict.fromkeys(urls) if not excluded(u, cfg)]
    removed = 0
    for d in load_index():
        if d.get("source") == "web" and excluded(d.get("url", ""), cfg):
            delete(d["id"])
            removed += 1
    pages = _page_texts(urls, progress)
    docs = load_index()
    by_url = {d["url"]: d for d in docs if d.get("source") == "web"}
    report = {"nuevos": 0, "actualizados": 0, "sin_cambios": 0, "no_en_web": 0, "excluidos": removed,
              "errores": len(urls) - len(pages), "resumen_fallido": 0, "motivo": ""}
    to_summarize = []  # (doc, texto) que necesitan resumen nuevo
    for u, (title, text) in pages.items():
        text = text[:MAX_DOC_CHARS]
        if len(text) < 80:
            continue
        h = _hash(text)
        d = by_url.get(u)
        if d is None:
            d = {"id": uuid.uuid4().hex[:10], "title": title, "type": _guess_type(u), "use": "publico", "source": "web",
                 "filename": "", "url": u, "status": "activo", "hash": h, "chars": len(text),
                 "added": date.today().isoformat(), "updated": date.today().isoformat(), "summary": ""}
            _write_text(d["id"], text)
            docs.append(d)
            to_summarize.append((d, text))
            report["nuevos"] += 1
        elif d.get("hash") != h:
            _write_text(d["id"], text)
            d.update(hash=h, chars=len(text), updated=date.today().isoformat())
            to_summarize.append((d, text))
            report["actualizados"] += 1
        else:
            report["sin_cambios"] += 1
            if not d.get("summary"):
                to_summarize.append((d, text))
        if d.get("status") == "no_en_web":
            d["status"] = "activo"
    save_index(docs)

    from concurrent.futures import ThreadPoolExecutor, as_completed

    def job(d, text):
        return d, summarize(cfg, d["title"], text)

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(job, d, t) for d, t in to_summarize]
        for i, f in enumerate(as_completed(futs), start=1):
            if progress:
                progress(i, len(futs), f"Resumiendo {i}/{len(futs)}")
            try:
                d, summary = f.result()
                d["summary"] = summary
            except Exception as e:  # noqa: BLE001 — sin resumen IA se usa el principio del texto
                report["resumen_fallido"] += 1
                report["motivo"] = str(e)[:200]
            if i % 10 == 0:
                save_index(docs)
    for d, t in to_summarize:
        if not d.get("summary"):
            d["summary"] = re.sub(r"\s+", " ", t)[:220] + "…"
    save_index(docs)
    for u, d in by_url.items():
        if u not in pages and urls and d.get("status") != "archivado":
            d["status"] = "no_en_web"
            report["no_en_web"] += 1
    save_index(docs)
    return report


# ------------------------------------------------------------------ lo que ven los agentes
def usable_docs() -> list[dict]:
    return [d for d in load_index() if d.get("status") == "activo" and d.get("use") in ("publico", "interno")]


def catalog() -> str:
    """Índice compacto para el sistema de los agentes."""
    docs = usable_docs()
    if not docs:
        return ""
    lines = [f"- [{d['id']}] ({'PÚBLICO' if d['use'] == 'publico' else 'INTERNO'} · {TYPES.get(d['type'], d['type'])}) "
             f"{d['title']}: {d.get('summary', '')}" for d in docs]
    return "\n".join(lines)


LIBRARY_RULES = """
BIBLIOTECA DE KNOSSOS (documentos revisados por el equipo; consúltalos con consultar_biblioteca pasando sus ids):
- Antes de escribir o planificar sobre un tema, mira si hay documentos relevantes y léelos. Es la mejor fuente
  de historias, ejemplos, objeciones reales y datos.
- PÚBLICO: puedes usar y citar clientes, cifras y detalles tal y como aparecen.
- INTERNO: úsalo para entender, dar criterio o inspirarte, pero NUNCA menciones el cliente, las cifras ni
  ningún detalle que permita identificarlo. Cuéntalo como patrón («en muchos proyectos vemos…»).
- Si usas un documento, añade su id a "sources".
"""

READ_TOOL = {"name": "consultar_biblioteca", "description": "Lee el texto de uno o varios documentos de la biblioteca.",
             "input_schema": {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "string"},
                                                                       "description": "Ids del índice (máx. 5)"}},
                              "required": ["ids"]}}


def read_for_agent(args: dict) -> str:
    out = []
    allowed = {d["id"]: d for d in usable_docs()}
    for doc_id in args.get("ids", [])[:5]:
        d = allowed.get(doc_id)
        if not d:
            out.append(f"[{doc_id}] no existe o no está disponible.")
            continue
        tag = "PÚBLICO (se puede citar)" if d["use"] == "publico" else "INTERNO (no mencionar cliente, cifras ni detalles)"
        out.append(f"### [{doc_id}] {d['title']} — {tag}\n{read_text(doc_id)[:READ_CHARS]}")
    return "\n\n".join(out) or "Sin resultados."


def helpers() -> dict:
    """Herramienta auxiliar para llm.call_tool (si hay biblioteca)."""
    return {"consultar_biblioteca": {"schema": READ_TOOL, "fn": read_for_agent}} if usable_docs() else {}