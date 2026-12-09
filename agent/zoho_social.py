"""Cliente mínimo de Zoho Social REST API v2 (subida de imágenes, validación y programación).
Docs: https://www.zoho.com/social/api/introduction.html
Scopes del Self Client: ZohoSocial.Organization.READ,ZohoSocial.Integration.READ,ZohoSocial.Publish.ALL,ZohoSocial.Media.ALL
"""
import os
import time
from pathlib import Path

import requests
from PIL import Image

SOCIAL_DOMAINS = {"com": "social.zoho.com", "eu": "social.zoho.eu", "in": "social.zoho.in",
                  "com.au": "social.zoho.com.au", "jp": "social.zoho.jp", "ca": "social.zohocloud.ca",
                  "sa": "social.zoho.sa", "ae": "social.zoho.ae"}
ACCOUNTS_DOMAINS = {"com": "accounts.zoho.com", "eu": "accounts.zoho.eu", "in": "accounts.zoho.in",
                    "com.au": "accounts.zoho.com.au", "jp": "accounts.zoho.jp", "ca": "accounts.zohocloud.ca",
                    "sa": "accounts.zoho.sa", "ae": "accounts.zoho.ae"}


class ZohoSocialError(RuntimeError):
    pass


class ZohoSocial:
    def __init__(self):
        dc = os.getenv("ZOHO_DC", "eu")
        self.base = f"https://{SOCIAL_DOMAINS[dc]}/social/v2"
        self.accounts = f"https://{ACCOUNTS_DOMAINS[dc]}/oauth/v2/token"
        self.portal_id = os.environ["ZOHO_SOCIAL_PORTAL_ID"]
        self.brand_id = os.environ["ZOHO_SOCIAL_BRAND_ID"]
        self._token, self._exp = None, 0.0

    # --- auth ---
    def _access_token(self) -> str:
        if self._token and time.time() < self._exp - 60:
            return self._token
        r = requests.post(self.accounts, params={
            "refresh_token": os.environ["ZOHO_REFRESH_TOKEN"],
            "client_id": os.environ["ZOHO_CLIENT_ID"],
            "client_secret": os.environ["ZOHO_CLIENT_SECRET"],
            "grant_type": "refresh_token"}, timeout=30)
        data = r.json()
        if "access_token" not in data:
            raise ZohoSocialError(f"OAuth falló: {data}")
        self._token, self._exp = data["access_token"], time.time() + int(data.get("expires_in", 3600))
        return self._token

    def _headers(self, json_body=True) -> dict:
        h = {"Authorization": f"Zoho-oauthtoken {self._access_token()}",
             "portal_id": self.portal_id, "brand_id": self.brand_id}
        if json_body:
            h["Content-Type"] = "application/json"
        return h

    def _post(self, path: str, body: dict) -> dict:
        r = requests.post(f"{self.base}{path}", headers=self._headers(), json=body, timeout=60)
        if r.status_code >= 400:
            raise ZohoSocialError(f"{path} → {r.status_code}: {r.text}")
        return r.json()

    # --- media ---
    def upload_image(self, path: str, alt_text: str = "") -> dict:
        with open(path, "rb") as f:
            r = requests.post(f"{self.base}/medias/upload", headers=self._headers(json_body=False),
                              files={"file": (Path(path).name, f, "image/png")}, timeout=120)
        if r.status_code >= 400:
            raise ZohoSocialError(f"upload → {r.status_code}: {r.text}")
        d = r.json()["data"]
        w, h = Image.open(path).size
        return {"file_path": d["file_path"], "name": d["file_name"], "size": d["file_size"],
                "type": "image", "format": d["type"], "width": w, "height": h, "alt_text": alt_text}

    # --- posts ---
    def build_post(self, copy_by_network: dict, medias: list[dict], schedule_ms: int,
                   medias_by_network: dict | None = None) -> dict:
        """Un 'message' por red para poder usar copy (e imágenes) distintos en cada una."""
        messages = []
        for network, text in copy_by_network.items():
            m = (medias_by_network or {}).get(network, medias)
            msg = {"channels": [{"network": network, "brand_id": self.brand_id}], "message": text,
                   "has_media": "image" if m else "none"}
            if m:
                # X admite máx. 4 imágenes; LinkedIn/Facebook más. Recortamos por seguridad.
                msg["medias"] = m[:4] if network == "twitter" else m
            messages.append(msg)
        return {"post": {"messages": messages, "schedule_time": schedule_ms, "type": "schedule"}}

    def validate(self, post: dict) -> dict:
        return self._post("/posts/validate", post)

    def schedule(self, post: dict) -> dict:
        return self._post("/posts/schedules", post)

    def channels(self) -> list[dict]:
        """Redes conectadas a la marca (docs: channels.html)."""
        r = requests.get(f"{self.base}/channels", params={"fields": "id,name,network,status"},
                         headers=self._headers(json_body=False), timeout=30)
        if r.status_code >= 400:
            raise ZohoSocialError(f"channels → {r.status_code}: {r.text}")
        return r.json().get("data", [])

    def delete_scheduled(self, post_id: str):
        """Cancela un post programado (docs: delete-schedules-by-id.html)."""
        r = requests.delete(f"{self.base}/posts/schedules/{post_id}", headers=self._headers(json_body=False), timeout=60)
        if r.status_code >= 400:
            raise ZohoSocialError(f"delete → {r.status_code}: {r.text}")


def validation_errors(check: dict) -> str:
    """Convierte la respuesta de /posts/validate en un texto legible."""
    if check.get("status") == "success":
        return ""
    parts = [f"{d.get('network')}: {'; '.join(d.get('errors', []))}" for d in check.get("data", [])]
    return " · ".join(parts) or str(check)