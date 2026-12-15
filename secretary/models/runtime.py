"""Forward one model completion to the embedded Corps."""
import asyncio

from secretary.images import image_parts, validated
from secretary.models.corps import single_model_request
from secretary.models.credentials import provider_config


def complete_text(settings, instruction, cancelled=None, on_evidence=None, images=None):
    config = provider_config(settings.value, settings.connections, settings.legacy_command)
    selected = validated(images)
    text_channel = config.get("provider") in {"codex-app-server", "command"}
    response = asyncio.run(single_model_request({
        "purpose": "text", "config": config, "instruction": instruction,
        "history": [{"role": "user", "content": "Return only the requested text. Do not use tools."}],
        "schemas": {}, "images": selected if text_channel else image_parts(selected),
    }, cancelled))
    if text_channel:
        if on_evidence is not None and response.get("evidence"):
            on_evidence(response["evidence"])
        return response["text"]

    items = response["output"]
    if not isinstance(items, list) or any(item.get("type") not in {"message", "reasoning"}
            or item.get("status") not in {None, "completed"} for item in items):
        raise RuntimeError("RESPONSES_TERMINAL_NOT_COMPLETED")
    text = "".join(part["text"] for item in items if item.get("type") == "message"
                   for part in item.get("content", []) if part.get("type") == "output_text")
    if not text.strip() or len(text.encode("utf-8")) > 32_000:
        raise RuntimeError("AGENT_OUTPUT_INVALID")
    if on_evidence is not None:
        usage = response.get("usage") or {}
        incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
        known = type(incoming) is int and incoming >= 0 and type(outgoing) is int and outgoing >= 0
        on_evidence({"status": "completed", "runtime": "corps", "usageKnown": known,
                     "usageSource": "provider-response" if known else "unknown",
                     **({"inputTokens": incoming, "outputTokens": outgoing} if known else {})})
    return text.strip()
