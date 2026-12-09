"""Asistente para dejar Zoho Social listo.

  python setup_zoho.py --code 1000.xxxx   1) cambia el código del Self Client por el refresh token (lo guarda en .env)
  python setup_zoho.py                     2) lista portales, marcas y redes; si solo hay uno, guarda portal y marca en .env
  python setup_zoho.py --brand 1000...     2b) elige una marca concreta y la guarda en .env
  python setup_zoho.py --check             3) comprobación final: redes conectadas y validación de un post de prueba
                                              (valida, NO publica ni programa nada)
"""
import argparse
import os
import re
import time
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".env"
load_dotenv(ENV)

from agent.zoho_social import ACCOUNTS_DOMAINS, SOCIAL_DOMAINS, ZohoSocial, validation_errors  # noqa: E402

DC = os.getenv("ZOHO_DC", "eu")
BASE = f"https://{SOCIAL_DOMAINS[DC]}/social/v2"
NET_NAMES = {"linkedinpage": "Página de LinkedIn", "linkedinprofile": "LinkedIn personal (CEO)", "twitter": "X",
             "facebookpage": "Página de Facebook", "instagram": "Instagram"}


def set_env(key: str, value: str):
    text = ENV.read_text(encoding="utf-8") if ENV.exists() else ""
    line = f"{key}={value}"
    if re.search(rf"^{key}=", text, re.M):
        text = re.sub(rf"^{key}=.*$", line, text, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\n{line}\n"
    ENV.write_text(text, encoding="utf-8")
    os.environ[key] = value


def exchange(code: str):
    r = requests.post(f"https://{ACCOUNTS_DOMAINS[DC]}/oauth/v2/token", params={
        "grant_type": "authorization_code", "client_id": os.environ["ZOHO_CLIENT_ID"],
        "client_secret": os.environ["ZOHO_CLIENT_SECRET"], "code": code}, timeout=30).json()
    if "refresh_token" not in r:
        raise SystemExit(f"✖ Zoho respondió: {r}\n  (¿código caducado o ya usado? Genera otro.)")
    set_env("ZOHO_REFRESH_TOKEN", r["refresh_token"])
    print("✔ Refresh token guardado en .env. Siguiente paso: python setup_zoho.py")


def token() -> str:
    r = requests.post(f"https://{ACCOUNTS_DOMAINS[DC]}/oauth/v2/token", params={
        "grant_type": "refresh_token", "refresh_token": os.environ["ZOHO_REFRESH_TOKEN"],
        "client_id": os.environ["ZOHO_CLIENT_ID"], "client_secret": os.environ["ZOHO_CLIENT_SECRET"]}, timeout=30).json()
    if "access_token" not in r:
        raise SystemExit(f"✖ No se pudo obtener token: {r}")
    return r["access_token"]


def get(path: str, tok: str, params: dict | None = None, **headers) -> list[dict]:
    r = requests.get(f"{BASE}{path}", params=params, headers={"Authorization": f"Zoho-oauthtoken {tok}", **headers},
                     timeout=30)
    if r.status_code >= 400:
        raise SystemExit(f"✖ {path}: {r.status_code} {r.text}")
    return r.json().get("data", [])


def explore(brand_choice: str | None):
    tok = token()
    portals = get("/socialportals", tok)
    for p in portals:
        print(f"\nPORTAL  {p.get('portal_name')}  →  {p['id']}")
        brands = get("/socialbrands", tok, {"offset": 0, "limit": 50, "fields": "id,name,is_default"}, portal_id=str(p["id"]))
        for b in brands:
            print(f"  MARCA  {b.get('name')}{' (por defecto)' if b.get('is_default') else ''}  →  {b['id']}")
            for c in get("/channels", tok, {"fields": "id,name,network,status"}, portal_id=str(p["id"]), brand_id=str(b["id"])):
                ok = "✔" if c.get("status") == "token_active" else "⚠ reconectar"
                print(f"     {ok}  {NET_NAMES.get(c.get('network'), c.get('network')):<26} {c.get('name')}")
    if len(portals) == 1:
        set_env("ZOHO_SOCIAL_PORTAL_ID", str(portals[0]["id"]))
        brands = get("/socialbrands", tok, {"offset": 0, "limit": 50, "fields": "id,name"}, portal_id=str(portals[0]["id"]))
        chosen = next((b for b in brands if str(b["id"]) == brand_choice), None) if brand_choice else (
            brands[0] if len(brands) == 1 else None)
        if chosen:
            set_env("ZOHO_SOCIAL_BRAND_ID", str(chosen["id"]))
            print(f"\n✔ Guardado en .env: portal {portals[0]['id']} y marca «{chosen['name']}» ({chosen['id']}).")
            print("  Siguiente paso: python setup_zoho.py --check")
        else:
            print(f"\n✔ Portal guardado en .env. Hay varias marcas: elige la de Knossos con\n"
                  f"  python setup_zoho.py --brand ID_DE_LA_MARCA")


def check():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    zs = ZohoSocial()
    chans = zs.channels()
    by_net = {c["network"]: c for c in chans}
    wanted = list(cfg["channels"]) + (["linkedinprofile"] if cfg.get("ceo", {}).get("enabled") else [])
    print("Redes que usa el agente:")
    problems = 0
    for net in wanted:
        c = by_net.get(net)
        if not c:
            problems += 1
            print(f"  ✖ {NET_NAMES.get(net, net)}: no está conectada en esta marca de Zoho Social")
        elif c.get("status") != "token_active":
            problems += 1
            print(f"  ⚠ {NET_NAMES.get(net, net)} ({c.get('name')}): hay que reconectarla en Zoho Social")
        else:
            print(f"  ✔ {NET_NAMES.get(net, net)}: {c.get('name')}")
    ok_nets = [n for n in wanted if n in by_net and by_net[n].get("status") == "token_active"]
    if ok_nets:
        body = zs.build_post({n: "Prueba de validación del agente de contenido (no se publica)." for n in ok_nets},
                             [], int((time.time() + 7 * 86400) * 1000))
        errors = validation_errors(zs.validate(body))
        print("\nValidación de un post de prueba (no se programa nada):", "✔ correcta" if not errors else f"✖ {errors}")
        problems += bool(errors)
    print("\n✔ Todo listo para programar." if not problems else
          "\nCorrige lo marcado y vuelve a ejecutar --check. Si una red no la vais a usar, quítala de "
          "config.yaml → channels (o desactiva ceo).")
    if not problems and os.getenv("ZOHO_DRY_RUN"):
        print("Recuerda: mientras ZOHO_DRY_RUN=1 esté en .env, la app solo simula. Bórralo para programar de verdad.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", help="Código generado en el Self Client")
    ap.add_argument("--brand", help="ID de la marca a usar")
    ap.add_argument("--check", action="store_true", help="Comprobación final sin publicar nada")
    a = ap.parse_args()
    if a.code:
        exchange(a.code)
    elif a.check:
        check()
    else:
        explore(a.brand)