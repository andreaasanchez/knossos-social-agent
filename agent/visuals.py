"""Renderiza las imágenes (1080x1350, 4:5) desde templates/card.html con Playwright."""
import base64
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True)


def _logo(path: str | None) -> str | None:
    if not path or not (ROOT / path).exists():
        return None
    return "data:image/png;base64," + base64.b64encode((ROOT / path).read_bytes()).decode()


def _font(name: str) -> str | None:
    """Tipografía incrustada desde assets/fonts/<Nombre>.ttf (funciona sin internet). Si no está, Google Fonts."""
    f = ROOT / "assets" / "fonts" / f"{name.replace(' ', '')}.ttf"
    return base64.b64encode(f.read_bytes()).decode() if f.exists() else None


def _pages(item: dict, cfg: dict) -> list[dict]:
    b, v, fmt = cfg["brand"], item["post"]["visual"], item["format"]
    theme = item.get("theme", "dark")
    main = _logo(b.get("logo") or b.get("logo_dark"))
    white = _logo(b.get("logo_white") or b.get("logo_light")) or main
    logos = {"light": main, "dark": main, "accent": white}
    base = {"c": b["colors"], "v": v, "handle": b["handle"], "font": b.get("font", "Montserrat"),
            "font_data": _font(b.get("font", "Montserrat")),
            "site": b["website"].replace("https://", "").rstrip("/")}
    if fmt != "carousel":
        return [{**base, "kind": fmt, "theme": theme, "logo": logos[theme]}]
    slides = v.get("slides", [])
    total = len(slides) + 2
    pages = [{**base, "kind": "cover", "theme": theme, "logo": logos[theme], "first": True, "index": 1, "total": total}]
    pages += [{**base, "kind": "slide", "theme": "light", "logo": logos["light"], "s": s, "index": i, "total": total}
              for i, s in enumerate(slides, start=2)]
    pages.append({**base, "kind": "cta", "theme": theme, "logo": logos[theme], "last": True, "index": total, "total": total})
    return pages


def render_post(item: dict, cfg: dict, out_dir: Path, slug: str) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    tpl = env.get_template("card.html")
    files = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1350})
        for i, ctx in enumerate(_pages(item, cfg), start=1):
            page.set_content(tpl.render(**ctx), wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            path = out_dir / f"{slug}-{i:02d}.png"
            page.screenshot(path=str(path))
            files.append(str(path))
        browser.close()
    return files


def carousel_pdf(images: list[str], out: Path) -> str:
    """Une las slides en un PDF: en LinkedIn se publica como documento deslizable."""
    from PIL import Image
    pages = [Image.open(f).convert("RGB") for f in images]
    pages[0].save(out, save_all=True, append_images=pages[1:], resolution=150)
    return str(out)


def render_shot(item: dict, cfg: dict, own_path: str, out_dir: Path, slug: str) -> str:
    """Enmarca una imagen propia (captura de pantalla) con la marca: titular arriba y la captura en una ventana."""
    b = cfg["brand"]
    theme = item.get("theme") or "dark"
    main = _logo(b.get("logo") or b.get("logo_dark"))
    white = _logo(b.get("logo_white") or b.get("logo_light")) or main
    own = item.get("own", {})
    v = {"headline": own.get("headline") or item["post"]["visual"].get("headline") or item["topic"],
         "body": own.get("caption", "")}
    data = base64.b64encode(Path(own_path).read_bytes()).decode()
    ctx = {"c": b["colors"], "v": v, "handle": b["handle"], "font": b.get("font", "Montserrat"),
           "font_data": _font(b.get("font", "Montserrat")), "site": b["website"].replace("https://", "").rstrip("/"),
           "kind": "shot", "theme": theme, "logo": {"light": main, "dark": main, "accent": white}[theme],
           "shot": f"data:image/png;base64,{data}"}
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{slug}-shot.png"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1350})
        page.set_content(env.get_template("card.html").render(**ctx), wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.screenshot(path=str(path))
        browser.close()
    return str(path)


def render_x_summary(item: dict, cfg: dict, out_dir: Path, slug: str) -> str:
    """Una sola imagen (1200x1200) que resume el carrusel para X, que solo admite 4 imágenes por post."""
    b = cfg["brand"]
    theme = item.get("theme") or "dark"
    main = _logo(b.get("logo") or b.get("logo_dark"))
    white = _logo(b.get("logo_white") or b.get("logo_light")) or main
    v = item.get("x_visual") or {"headline": item["post"]["visual"].get("headline", ""),
                                 "slides": item["post"]["visual"].get("slides", [])}
    ctx = {"c": b["colors"], "v": v, "handle": b["handle"], "font": b.get("font", "Montserrat"),
           "font_data": _font(b.get("font", "Montserrat")), "site": b["website"].replace("https://", "").rstrip("/"),
           "kind": "xsummary", "theme": theme, "logo": {"light": main, "dark": main, "accent": white}[theme]}
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{slug}-x.png"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 1200})
        page.set_content(env.get_template("card.html").render(**ctx), wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.screenshot(path=str(path))
        browser.close()
    return str(path)