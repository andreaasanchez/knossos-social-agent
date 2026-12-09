"""Llamadas a Claude con razonamiento previo (adaptive thinking) y nivel de esfuerzo configurable.

config.yaml → quality:
  editorial_model / content_model / editor_model: modelo de cada agente
  editorial_effort / content_effort / editor_effort: low | medium | high (cuánto piensa antes de responder)
"""
import os

import anthropic

DEFAULT_MODELS = {"editorial": "claude-opus-5-5", "content": "claude-sonnet-5-5", "editor": "claude-sonnet-5-5",
                  "library": "claude-sonnet-5-5"}

_client = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(timeout=900)
    return _client


def create(cfg: dict, role: str, **params):
    """Una llamada a Messages con razonamiento activado. Usa streaming para respuestas largas."""
    q = cfg.get("quality", {})
    model = q.get(f"{role}_model") or os.getenv("CLAUDE_MODEL") or DEFAULT_MODELS[role]
    effort = q.get(f"{role}_effort", "high")
    params.setdefault("max_tokens", 32000)
    extra = {"thinking": {"type": "adaptive"}, "output_config": {"effort": effort}}
    with client().messages.stream(model=model, extra_body=extra, **params) as stream:
        return stream.get_final_message()


def call_tool(cfg: dict, role: str, system: str, user: str, tool: dict, helpers: dict | None = None) -> dict:
    """Pide a Claude que piense y entregue el resultado a través de `tool` (JSON validado por esquema).

    `helpers` son herramientas auxiliares que puede usar antes de entregar (p. ej. consultar la biblioteca):
    {nombre: {"schema": {...}, "fn": callable(input) -> str}}.
    Con razonamiento activado no se puede forzar la herramienta, así que se pide y se reintenta si no la usa."""
    helpers = helpers or {}
    tools = [tool] + [h["schema"] for h in helpers.values()]
    msgs = [{"role": "user", "content": user}]
    for _ in range(10):
        resp = create(cfg, role, system=system, tools=tools, messages=msgs)
        calls = [b for b in resp.content if b.type == "tool_use"]
        final = next((b for b in calls if b.name == tool["name"]), None)
        if final:
            return final.input
        msgs.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in resp.content]})
        if calls:
            results = []
            for b in calls:
                try:
                    out = helpers[b.name]["fn"](b.input) if b.name in helpers else f"Herramienta desconocida: {b.name}"
                except Exception as e:  # noqa: BLE001
                    out = f"Error: {e}"
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out})
            msgs.append({"role": "user", "content": results})
        else:
            msgs.append({"role": "user", "content": f"Entrega el resultado llamando a la herramienta {tool['name']}."})
    raise RuntimeError(f"Claude no entregó el resultado con {tool['name']}")