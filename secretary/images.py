"""Private image inputs. Only an explicitly selected set crosses a model or platform boundary."""
import base64
import hashlib
import json
import re


MAX_BYTES = 512 * 1024
MAX_ENVELOPE = 768 * 1024


def validated(images):
    if images is None:
        return []
    if not isinstance(images, list) or len(images) > 4:
        raise ValueError("每次最多选择四张图片。")
    total = 0
    seen = set()
    for item in images:
        if not isinstance(item, dict) or set(item) != {"id", "mime", "sha256", "base64"}:
            raise ValueError("图片附件格式无效。")
        identity = item["id"]
        if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", identity) or identity in seen:
            raise ValueError("图片标识无效或重复。")
        seen.add(identity)
        encoded = item["base64"]
        if not isinstance(encoded, str) or len(encoded) > ((MAX_BYTES - total + 2) // 3) * 4:
            raise ValueError("每次发送的图片合计最多 512 KiB。")
        raw = base64.b64decode(encoded, validate=True)
        total += len(raw)
        if total > MAX_BYTES or item["sha256"] != hashlib.sha256(raw).hexdigest():
            raise ValueError("图片大小或摘要与所选内容不符。")
        mime = None
        if len(raw) >= 24 and raw.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif len(raw) >= 4 and raw.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif len(raw) >= 10 and raw[:6] in (b"GIF87a", b"GIF89a"):
            mime = "image/gif"
        elif len(raw) >= 16 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            mime = "image/webp"
        if mime is None or item["mime"] != mime:
            raise ValueError("请选择 PNG、JPEG、GIF 或 WebP 图片。")
    return images


def manifest(images):
    return [{k: item[k] for k in ("id", "mime", "sha256")} for item in images]


def delegation_selection(images, ids):
    if ids is None:
        return []
    if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids) or len(ids) != len(set(ids)):
        raise ValueError("请选择本次附件中交给员工的图片。")
    if set(ids) - {image["id"] for image in images}:
        raise ValueError("只能将本次选择的图片交给员工。")
    return [image["id"] for image in images if image["id"] in ids]


def run_image_record(store, work, job):
    run = store.get("runtime", "secretary-run:" + job["id"])
    key = (run or {}).get("imageControlId")
    if not key:
        source = store.get("message", job["messageId"]) if job.get("messageId") else work
        key = (source or {}).get("imageKey")
    return (store.get("runtime", key) if key else None) or {}


def image_parts(images):
    return [{"type": "input_image", "image_url": "data:" + item["mime"] + ";base64," + item["base64"]} for item in images]


def with_images(history, images):
    if not images:
        return history
    return [*history, {"role": "user", "content": image_parts(images)}]


def command_input(instruction, images=None):
    selected = validated(images)
    if not selected:
        return instruction.encode("utf-8")
    return json.dumps({"format":"aiw.private-model.images.v1", "instruction":instruction, "images":selected},
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")
