"""Versioned text edits. Existing originals are never overwritten by this adapter."""
from __future__ import annotations

import base64
from codecs import BOM_UTF8
import hashlib
import json
import os
from pathlib import Path
import re
import uuid
import difflib
import itertools

from secretary.assistant.local_files import file_tools
from secretary.models.corps import operation as corps_operation


LIMIT = 512_000
TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".rst", ".csv", ".json", ".yaml", ".yml", ".toml", ".log"}


class FileNotExecuted(ValueError):
    """A rejected precondition, before publishing any user-visible bytes."""


def digest(value):
    return hashlib.sha256(value).hexdigest()


def snapshot(path, *, expected=None):
    raw, encoding = file_tools(expected).file_snapshot(path)
    return raw, raw.decode(encoding), encoding


def operation_diff(store, directory, identity):
    record = store.get("decision", identity)
    if not record or record.get("kind") != "FILE_OPERATION" or record.get("state") != "SUCCEEDED" or not record.get("backup"):
        raise ValueError("这项操作没有已确认的修订差异。")
    backup = Path(record["backup"])
    if backup.is_symlink() or backup.resolve().parent != (Path(directory) / "file-backups").resolve():
        raise ValueError("备份位置无效。")
    before, before_text, _encoding = snapshot(backup.resolve())
    after, after_text, _encoding = snapshot(Path(record["path"]).absolute())
    if digest(before) != record["beforeVersion"] or digest(after) != record["afterVersion"]:
        raise ValueError("原备份或修订副本已经变化，不能展示为原操作差异。")
    lines = list(itertools.islice(difflib.unified_diff(before_text.splitlines(keepends=True), after_text.splitlines(keepends=True),
        fromfile=record["originalPath"], tofile=record["path"]), 2001))
    text = "".join(lines[:2000])
    return {"diff": text[:32000], "truncated": len(lines) > 2000 or len(text) > 32000, "originalUnchanged": True}


class SafeFiles:
    def __init__(self, host):
        self.host = host

    def record_corps_edit(self, path, edit):
        identity = uuid.uuid4().hex
        path = Path(path)
        backup = Path(edit["backupPath"])
        if (backup.parent != path.parent or not backup.name.startswith(f".{path.name[:48]}.corps-")
                or backup.suffix != ".bak"
                or any(not re.fullmatch(r"[a-f0-9]{64}", edit.get(key, "")) for key in ("beforeVersion", "afterVersion"))):
            raise ValueError("Corps 编辑备份记录无效，请核对原文件。")
        self.host.store.put("decision", "file-op:" + identity,
                            {"kind": "FILE_OPERATION", "state": "SUCCEEDED", "resultStatus": "EDITED",
                             "path": str(path), "originalPath": str(path), "backup": str(backup),
                             "beforeVersion": edit["beforeVersion"], "afterVersion": edit["afterVersion"],
                             "runId": self.host.run_id, "receiptKey": self.host.tool_receipt}, 0)
        return identity

    def read(self, action, approved=False):
        path = self.host.path(action, approved)
        offset, limit = action.get("offset", 0), action.get("limit", 30000)
        if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 30000:
            raise ValueError("读取范围无效。")
        raw, text, encoding = snapshot(path, expected=getattr(self.host, "corps_location", None))
        version = digest(raw)
        content = text[offset:offset + limit]
        reads = getattr(self.host, "file_reads", {})
        previous = reads.get(str(path), {})
        ranges = previous.get("ranges", []) if previous.get("version") == version else []
        ranges = sorted(ranges + [[offset, offset + len(content)]])
        covered = 0
        for start, end in ranges:
            if start > covered:
                break
            covered = max(covered, end)
        reads[str(path)] = {"version": version, "complete": covered >= len(text), "ranges": ranges}
        self.host.file_reads = reads
        if getattr(self.host, "run_id", None) and self.host.store:
            self.host.persist_file_reads(reads)
        return {"path": str(path), "version": version, "text": content,
                "offset": offset, "nextOffset": offset + len(content) if offset + len(content) < len(text) else None,
                "complete": offset == 0 and len(content) == len(text),
                "truncated": offset > 0 or len(content) < len(text), "encoding": encoding,
                "newline": "CRLF" if "\r\n" in text else "LF"}

    def perform(self, action, approved=False):
        kind = action["action"]
        if kind == "read_file":
            return self.read(action, approved)
        if kind == "apply_edit":
            # A compare-then-replace is not a filesystem CAS. Keep this explicit
            # until an actual platform adapter proves its exclusion boundary.
            raise FileNotExecuted("此平台尚未启用可靠的原文件写回。修订副本已保留，请使用副本或交给专业文件工具处理。")
        if kind == "restore_file":
            return self.restore(action, approved)
        if kind == "prepare_edit":
            return self.prepare(action, approved)
        path = self.host.path(action, approved)
        text = action.get("text")
        if not isinstance(text, str) or len(text.encode("utf-8")) > LIMIT:
            raise FileNotExecuted("保存内容不是文本或超过 512 KB。")
        if path.suffix.lower() not in TEXT_SUFFIXES:
            raise FileNotExecuted("此文件格式需要专门工具；没有按普通文本写入。")
        if path.exists():
            if kind == "create_file":
                raise FileNotExecuted("同名文件已经存在，create_file 不会覆盖或替代它。")
            raw, _old, encoding = snapshot(path, expected=getattr(self.host, "corps_location", None))
            expected = action.get("expectedVersion")
            if expected is None or expected != digest(raw):
                raise FileNotExecuted("覆盖已有文件需要读取时的 expectedVersion；请先读取并准备修订副本。")
            observed = getattr(self.host, "file_reads", {}).get(str(path), {})
            if observed.get("version") != expected or observed.get("complete") is not True:
                raise FileNotExecuted("本次请求没有完整读取原文件，不能生成整篇替换。请使用精确的局部编辑。")
            return self.publish(path, text.encode(encoding), "DRAFT_READY", raw)
        return self.publish(path, text.encode("utf-8"), "CREATED")

    def prepare(self, action, approved):
        path = self.host.path(action, approved)
        if path.suffix.lower() not in TEXT_SUFFIXES:
            raise FileNotExecuted("此格式不能使用普通文本编辑工具。")
        raw, original, encoding = snapshot(path, expected=getattr(self.host, "corps_location", None))
        if action.get("expectedVersion") != digest(raw):
            raise FileNotExecuted("文件版本已经变化，未应用修改。请重新读取。")
        if getattr(self.host, "file_reads", {}).get(str(path), {}).get("version") != digest(raw):
            raise FileNotExecuted("请先在本次请求中读取原文件及版本。")
        edits = action.get("edits")
        if not isinstance(edits, list) or not 1 <= len(edits) <= 32:
            raise FileNotExecuted("请提供 1–32 个精确的文本替换。")
        ranges = []
        for edit in edits:
            if not isinstance(edit, dict) or set(edit) != {"old", "new"}:
                raise FileNotExecuted("每项编辑必须包含 old 和 new。")
            old, new = edit["old"], edit["new"]
            if not isinstance(old, str) or not isinstance(new, str) or (not old and original != "") or original.count(old) != 1:
                raise FileNotExecuted("原文必须精确匹配且仅出现一次，未猜测修改位置。")
            start = original.index(old)
            ranges.append((start, start + len(old), new))
        ranges.sort()
        if any(left[1] > right[0] for left, right in zip(ranges, ranges[1:])):
            raise FileNotExecuted("修改位置重叠，未应用。")
        revised = original
        for start, end, new in reversed(ranges):
            revised = revised[:start] + new + revised[end:]
        data = revised.encode(encoding)
        if len(data) > LIMIT:
            raise FileNotExecuted("修订内容超过上限。")
        # Recheck before creating a copy, while making no claim to lock others.
        if digest(path.read_bytes()) != digest(raw):
            raise FileNotExecuted("准备修订时原文件发生变化，未保存。")
        return self.publish(path, data, "DRAFT_READY", raw)

    def publish(self, original, data, status, before=None):
        operation = uuid.uuid4().hex
        target = original if status == "CREATED" else original.with_name(original.stem + ".aiw-" + operation[:8] + original.suffix)
        if target.is_symlink():
            raise ValueError("目标是符号链接，未写入。")
        target.parent.mkdir(parents=True, exist_ok=True)
        backup = None
        if before is not None:
            backup = self.host.settings.directory / "file-backups" / operation
            backup.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with open(backup, "xb") as stream:
                os.chmod(backup, 0o600)
                stream.write(before)
                stream.flush()
                os.fsync(stream.fileno())
        record = {"kind": "FILE_OPERATION", "state": "PREPARED", "path": str(target), "originalPath": str(original),
                  "runId": getattr(self.host, "run_id", None),
                  "receiptKey": getattr(self.host, "tool_receipt", None),
                  "afterVersion": digest(data), "beforeVersion": digest(before) if before is not None else None,
                  "backup": str(backup) if backup else None, "resultStatus": status}
        if self.host.store is None:
            raise ValueError("缺少持久操作记录，文件未写入。")
        library = file_tools(getattr(self.host, "corps_location", None))
        allowed_size = library.TEXT_LIMIT + (len(BOM_UTF8) if data.startswith(BOM_UTF8) else 0)
        saved = self.host.store.put("decision", "file-op:" + operation, record, 0)
        try:
            if len(data) > allowed_size:
                raise FileNotExecuted("保存内容超过 512 KB。")
            record["state"] = "COMMITTING"
            saved = self.host.store.put("decision", saved["id"], record, saved["revision"])
            try:
                library.write_file(target, data, exclusive=True)
            except FileExistsError:
                raise FileNotExecuted("同名目标已经存在，未覆盖原内容。") from None
            except library.UnsafeDestination as error:
                raise FileNotExecuted(str(error)) from None
            record["state"] = "SUCCEEDED"
            self.host.store.put("decision", saved["id"], record, saved["revision"])
        except FileNotExecuted:
            record["state"] = "NOT_EXECUTED"
            self.host.store.put("decision", saved["id"], record, saved["revision"])
            raise
        except Exception:
            record["state"] = "UNKNOWN" if record["state"] == "COMMITTING" else "NOT_EXECUTED"
            self.host.store.put("decision", saved["id"], record, saved["revision"])
            raise
        self.host.written.append(str(target))
        return {"path": str(target), "originalPath": str(original), "status": status,
                "saved": status == "CREATED", "originalUnchanged": before is not None,
                "beforeVersion": record["beforeVersion"], "afterVersion": record["afterVersion"],
                "operationId": operation, "editId": operation if before is not None else None,
                "note": "修订副本已保存，原文件保留。" if before is not None else "新文件已保存。"}

    def restore(self, action, approved):
        operation = action.get("operationId")
        if not isinstance(operation, str) or not operation.isalnum() or len(operation) != 32:
            raise ValueError("文件操作标识无效。")
        record = self.host.store.get("decision", "file-op:" + operation)
        if not record or record.get("kind") != "FILE_OPERATION" or not record.get("backup"):
            raise ValueError("此操作没有可恢复的原文备份。")
        if record.get("resultStatus") == "EDITED":
            return self.restore_corps_edit(record, approved)
        path = self.host.path({"action": "restore_file", "path": record["originalPath"]}, approved)
        raw, _text, _encoding = snapshot(path, expected=getattr(self.host, "corps_location", None))
        if action.get("expectedCurrentVersion") != digest(raw):
            raise ValueError("原文件已变化，未覆盖你的后续编辑。")
        backup = Path(record["backup"])
        data = backup.read_bytes()
        if len(data) > LIMIT or digest(data) != record["beforeVersion"]:
            raise ValueError("备份校验失败。")
        # Recovery also creates a distinct copy. It cannot undo later edits.
        return self.publish(path, data, "DRAFT_READY", raw)

    def restore_corps_edit(self, source, approved, request_id=None):
        if source.get("state") != "SUCCEEDED":
            raise ValueError("此编辑尚无确认的还原来源。")
        path = self.host.path({"action": "restore_file", "path": source["originalPath"]}, approved=True)
        if path != Path(source["originalPath"]):
            raise ValueError("原文件路径已指向其他位置，未执行还原。")
        if not approved:
            from secretary.assistant.tools import ConfirmationRequired
            raise ConfirmationRequired(f"允许核对当前文件并还原原件 {path}？如果文件已变化或无法独占写入，会保存还原副本。",
                                       {"action": "restore_file", "operationId": source["id"].removeprefix("file-op:"),
                                        "expectedCurrentVersion": source["afterVersion"]})
        reference = request_id or getattr(self.host, "tool_receipt", None) or uuid.uuid4().hex
        identity = "file-op:" + digest((source["id"] + "\0" + reference).encode())[:32]
        existing = self.host.store.get("decision", identity)
        if existing:
            if existing.get("result"):
                return existing["result"]
            raise ValueError("此还原请求的结果待核对，请查看原回执。")
        backup = Path(source["backup"])
        expected = getattr(self.host, "corps_location", None)
        if backup.parent != path.parent or not backup.name.startswith(f".{path.name[:48]}.corps-") or backup.suffix != ".bak":
            raise ValueError("备份位置无效。")
        data, _text, _encoding = snapshot(backup, expected=expected)
        if digest(data) != source["beforeVersion"]:
            raise ValueError("备份校验失败。")
        record = {"kind": "FILE_OPERATION", "state": "COMMITTING", "resultStatus": "RESTORED",
                  "path": str(path), "originalPath": str(path), "runId": getattr(self.host, "run_id", None),
                  "receiptKey": getattr(self.host, "tool_receipt", None), "restoredFrom": source["id"],
                  "beforeVersion": source["afterVersion"], "afterVersion": source["beforeVersion"]}
        saved = self.host.store.put("decision", identity, record, 0)
        try:
            receipt = corps_operation("restore-content", expected=expected, path=str(path),
                                      base64=base64.b64encode(data).decode("ascii"), expectedVersion=source["afterVersion"])
            if receipt.get("rejected"):
                raise FileNotExecuted(receipt["rejected"])
            reason = receipt.get("reason")
            if receipt.get("restored") is True or reason == "already-restored":
                record["backup"] = receipt.get("backupPath")
                result = {"status": "RESTORED", "path": str(path), "operationId": identity.removeprefix("file-op:"),
                          "note": "原件已还原。" if not reason else "原件已是备份版本。"}
                self.host.written.append(str(path))
            elif reason in {"changed", "busy", "exclusive-write-unavailable"}:
                # A fallback creates its own publication receipt for reconciliation.
                record.update(state="FALLBACK", receiptKey=None)
                saved = self.host.store.put("decision", identity, record, saved["revision"])
                result = self.publish(path, data, "DRAFT_READY")
                notes = {"changed": "原件已变化，已保存可比较的还原副本。",
                         "busy": "无法独占写入原件，已保存还原副本。",
                         "exclusive-write-unavailable": "此系统使用副本还原，已保存还原副本。"}
                result.update(originalUnchanged=True, note=notes[reason])
                record.update(resultStatus="RESTORE_COPY", path=result["path"], copyReceipt="file-op:" + result["operationId"])
            else:
                raise ValueError("还原结果尚未确认，请核对操作回执。")
            record.update(state="SUCCEEDED", result=result)
        except FileNotExecuted:
            record["state"] = "NOT_EXECUTED"
            self.host.store.put("decision", identity, record, saved["revision"])
            raise
        except Exception:
            record["state"] = "UNKNOWN"
            self.host.store.put("decision", identity, record, saved["revision"])
            raise
        self.host.store.put("decision", identity, record, saved["revision"])
        return result


def restore_from_receipt(runtime, identity, request_id):
    from secretary.assistant.tools import DailyTools

    if not isinstance(identity, str) or not re.fullmatch(r"file-op:[a-f0-9]{32}", identity):
        raise ValueError("文件操作标识无效。")
    if not isinstance(request_id, str) or not re.fullmatch(r"[a-f0-9-]{36}", request_id):
        raise ValueError("还原请求标识无效。")
    source = runtime.store.get("decision", identity)
    if not source or source.get("kind") != "FILE_OPERATION" or source.get("resultStatus") != "EDITED":
        raise ValueError("此操作没有可还原的直接编辑备份。")
    tools = DailyTools(runtime.settings, "", store=runtime.store)
    tools.run_id = source.get("runId")
    return tools.files.restore_corps_edit(source, approved=True, request_id=request_id)
