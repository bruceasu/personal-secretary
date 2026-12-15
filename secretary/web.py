"""Local secretary HTTP service and browser session handling."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secretary.models.corps import close_workers, warm_worker
from secretary.platform.client import PlatformError
from secretary.platform.wish_watch import WishWatch
from secretary.storage.private import read_private, write_private
from secretary.runtime import PersonalChatError
from secretary.storage.sqlite import encode
from secretary.work.business import BusinessActions

UI_ROOT = Path(__file__).resolve().parents[1] / "ui"


def desktop_session_available():
    if any(os.environ.get(key) for key in ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY")):
        return False
    if sys.platform == "win32":
        return os.environ.get("SESSIONNAME", "").lower() != "services"
    if sys.platform == "darwin":
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def loopback_host(host):
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
        return address.is_loopback or bool(getattr(address, "ipv4_mapped", None) and address.ipv4_mapped.is_loopback)
    except ValueError:
        return False


def serve(runtime, host, port, public_origin=None, open_browser=True, open_desktop_pet=False):
    # Retain the old argument for callers; the service never launches the desktop.
    origin = public_origin or f"http://{'[' + host + ']' if ':' in host else host}:{port}"
    parsed = urllib.parse.urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("Explicit UI origin without path or credentials required")
    if not loopback_host(host) and (public_origin is None or parsed.scheme != "https"):
        raise ValueError("Remote UI requires an explicit HTTPS reverse-proxy origin")
    origin = origin.rstrip("/")
    cookie_name = "AIW_PERSONAL_" + hashlib.sha256((runtime.store.owner + runtime.store.worker).encode()).hexdigest()[:16]
    pairing = secrets.token_urlsafe(24)
    pairing_expiry = time.monotonic() + 300
    attach_token = secrets.token_urlsafe(32)
    local_attach = loopback_host(host) and loopback_host(parsed.hostname)
    attach_path = Path.home() / ".aiw-personal" / "desktop-attach" / (hashlib.sha256(origin.encode()).hexdigest() + ".json")
    attempts = 0
    session_path = runtime.store.path.parent / "ui-sessions.json"
    sessions = read_private(session_path, {})
    sessions = {key: value for key, value in sessions.items() if isinstance(value, dict) and value.get("expires", 0) > time.time()}
    stop = threading.Event()
    lock = threading.RLock()
    session_lock = threading.RLock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # No URL, credential, private request or reply logging.

        def respond(self, status, body, mime="application/json"):
            payload = body if isinstance(body, bytes) else body.encode() if isinstance(body, str) else encode(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.send_header("Content-Length", str(len(payload)))
            if getattr(self, "session_cookie", None):
                self.send_header("Set-Cookie", self.session_cookie)
                self.session_cookie = None
            self.end_headers()
            self.wfile.write(payload)

        def valid_host(self):
            authority = self.headers.get("Host", "").lower()
            if authority == parsed.netloc.lower():
                return True
            try:
                target = urllib.parse.urlsplit(f"{parsed.scheme}://{authority}")
                return (local_attach and loopback_host(target.hostname) and not target.username
                        and not target.password and not target.path and not target.query and not target.fragment
                        and (target.port or (443 if parsed.scheme == "https" else 80))
                        == (parsed.port or (443 if parsed.scheme == "https" else 80)))
            except ValueError:
                return False

        def request_origin(self):
            return f"{parsed.scheme}://{self.headers.get('Host', '')}"

        def local_request(self):
            # A public reverse proxy must not turn its loopback backend into local trust.
            return (local_attach and loopback_host(self.client_address[0])
                    and not any(name.lower().startswith("x-forwarded-") or name.lower() == "forwarded"
                                for name in self.headers))

        def new_session(self):
            with session_lock:
                return self.create_session()

        def create_session(self):
            key = secrets.token_urlsafe(32)
            value = {"csrf": secrets.token_urlsafe(32), "expires": time.time() + 12 * 3600}
            for expired in [token for token, item in sessions.items() if item["expires"] <= time.time()]:
                del sessions[expired]
            sessions[key] = value
            if len(sessions) > 64:
                del sessions[next(iter(sessions))]
            write_private(session_path, sessions)
            self.session_cookie = f"{cookie_name}={key}; Path=/; Max-Age=43200; HttpOnly; SameSite=Strict" + ("; Secure" if parsed.scheme == "https" else "")
            return value

        def session(self):
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie", ""))
                key = cookie.get(cookie_name)
            except Exception:
                return None
            with session_lock:
                session = sessions.get(key.value) if key else None
            if session and session["expires"] > time.time():
                return session
            return None

        def do_GET(self):
            if (not self.valid_host() or self.headers.get("Sec-Fetch-Site") == "cross-site"
                    or self.headers.get("Origin") not in {None, self.request_origin()}):
                self.respond(403, {"error": "Invalid UI host"})
                return
            files = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "application/javascript"),
                     "/console.css": ("console.css", "text/css"), "/pairing.js": ("pairing.js", "application/javascript"),
                     "/pairing.css": ("pairing.css", "text/css"),
                     "/appearance.js": ("appearance.js", "application/javascript"),
                     "/appearance.css": ("appearance.css", "text/css"),
                     "/i18n.js": ("i18n.js", "application/javascript")}
            appearance = {
                f"/appearance-{name}.webp"
                for name in ("secretary", "hud", "rpg", "hud-wink", "rpg-wink",
                             "avatar-hud", "avatar-rpg", "avatar-lady",
                             "preview-hud", "preview-rpg", "preview-lady")
            }
            if self.path in appearance:
                asset = UI_ROOT / "assets" / self.path[1:]
                if not asset.is_file():
                    self.respond(404, {"error": "Secretary appearance asset is missing"})
                    return
                self.respond(200, asset.read_bytes(), "image/webp")
                return
            if self.path in files:
                name, mime = files[self.path]
                self.respond(200, (UI_ROOT / name).read_text(encoding="utf-8"), mime)
                return
            if self.path == "/api/service/control":
                # Local session bootstrap must not queue behind a long business
                # request or read private work/chat just to stop the listener.
                if not self.local_request():
                    self.respond(403, {"error": "Direct local connection required"})
                    return
                session = self.session() or self.new_session()
                self.respond(200, {"csrf": session["csrf"], "state": "STOPPING" if stop.is_set() else "RUNNING"})
                return
            if stop.is_set():
                self.respond(503, {"error": "Personal service is stopping"})
                return
            with lock:
                session = self.session()
                if session is None and self.path == "/api/state" and self.local_request():
                    session = self.new_session()
                if session is None:
                    self.respond(401, {"error": "Personal login required"})
                elif urllib.parse.urlsplit(self.path).path == "/api/private-image":
                    import base64
                    query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    row = runtime.store.get("runtime", query.get("key", [""])[0])
                    images = row.get("images", []) if row and row.get("kind") in {"WORK_IMAGES", "SECRETARY_SUBMISSION", "SECRETARY_CONTROL", "ARCHIVED_PRIVATE_IMAGE"} else []
                    image = next((item for item in images if item["id"] == query.get("id", [""])[0]), None)
                    if image and image["mime"] in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
                        self.respond(200, base64.b64decode(image["base64"]), image["mime"])
                    else:
                        self.respond(404, {"error": "Unknown image"})
                elif self.path == "/api/state":
                    self.respond(200, {"csrf": session["csrf"], "ownerId": runtime.store.owner, "workerId": runtime.store.worker,
                        "platformOrigin": runtime.platform.base.removesuffix("/api/r1/authority"),
                        "serviceVersion": "daily-assistant-v2-sdk", "assistant": runtime.settings.public(),
                        "enabled": not runtime.settings.value.get("paused", False), "platformEnabled": runtime.enabled,
                        "modelConfigured": runtime.settings.configured(), "work": runtime.store.list("work"), "messages": runtime.store.chat_messages(limit=60),
                        "messageCount": sum(runtime.store.chat_counts().values()), "conversations": runtime.conversations.list(), "memories": runtime.store.list("memory"),
                        "platformConnection": runtime.platform_setup.public(),
                        "backgroundError": runtime.background_error,
                        "policies": runtime.store.list("policy"), "drafts": runtime.store.list("draft"), "deletedDrafts": runtime.store.deleted_drafts(), "templates": runtime.store.list("template"),
                        "todos": runtime.store.list("todo"), "decisions": runtime.store.list("decision"),
                        "runs": runtime.runs.public(), "localOAuth": self.local_request() and os.name == "nt",
                        "receipts": [{key: row[key] for key in ("request_id", "state", "receipt")} for row in runtime.store.pending()]})
                elif self.path == "/api/backup":
                    self.respond(200, runtime.store.backup())
                elif urllib.parse.urlsplit(self.path).path == "/api/history":
                    query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    self.respond(200, runtime.store.history(query.get("kind", [""])[0], query.get("id", [""])[0]))
                elif urllib.parse.urlsplit(self.path).path == "/api/platform/archived-history":
                    query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    archive = query.get("archiveId", [""])[0]
                    run = query.get("runId", [""])[0]
                    message_id = query.get("messageId", [None])[0]
                    offset = query.get("offset", ["0"])[0]
                    if (bool(archive) != bool(run) or max(len(archive), len(run), len(message_id or "")) > 128
                            or not offset.isascii() or not offset.isdecimal() or len(offset) > 9):
                        self.respond(400, {"code": "ARCHIVED_HISTORY_INVALID", "message": "归档记录或页码无效。"})
                    else:
                        page = (runtime.store.archived_run_events(archive, run, int(offset)) if run
                                else runtime.store.archived_runs(int(offset), message_id))
                        self.respond(200, page)
                elif urllib.parse.urlsplit(self.path).path == "/api/platform/diagnostics":
                    query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    try:
                        self.respond(200, runtime.platform_setup.diagnostics(query.get("planId", [None])[0]))
                    except PlatformError as error:
                        self.respond(502, {"code": "PLATFORM_DIAGNOSTICS_FAILED", "status": error.status})
                    except ValueError as error:
                        self.respond(422, {"code": "PLATFORM_DIAGNOSTICS_INVALID", "message": str(error)})
                else:
                    self.respond(404, {"error": "Unknown personal route"})

        def do_POST(self):
            nonlocal attempts, pairing, pairing_expiry
            if not self.valid_host() or self.headers.get("Origin") != self.request_origin():
                self.respond(403, {"error": "Same-origin personal UI required"})
                return
            try:
                length = int(self.headers.get("Content-Length", "-1"))
                from secretary.images import MAX_ENVELOPE, validated
                limit = {"/api/backup/restore": 16 * 1024 * 1024,
                         "/api/goal-submit": 3 * 1024 * 1024}.get(self.path, 32768)
                if self.path in {"/api/chat", "/api/work", "/api/run/control", "/api/goal-answer", "/api/bbs-answer",
                                  "/api/bbs-draft", "/api/question-preview", "/api/question-reply"}:
                    limit = MAX_ENVELOPE
                if length < 0 or length > limit or self.headers.get("Transfer-Encoding"):
                    self.respond(413, {"error": "Bounded JSON body required"})
                    return
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError()
                if self.path == "/api/service/shutdown":
                    # Native local service control: never available through a
                    # reverse proxy, an unauthenticated request, or a model tool.
                    session = self.session()
                    if (not self.local_request() or session is None
                            or not hmac.compare_digest(self.headers.get("X-CSRF-Token", ""), session["csrf"])):
                        self.respond(403, {"error": "Local personal session and CSRF token required"})
                        return
                    stop.set()
                    try:
                        self.respond(200, {"state": "STOPPING"})
                    finally:
                        # A lost response must not leave the service half-stopped.
                        # Stop the accept loop even if model cancellation fails.
                        # It must run outside the serve_forever thread.
                        threading.Thread(target=server.shutdown, daemon=True).start()
                        runtime.cancel()
                    return
                if stop.is_set():
                    self.respond(503, {"error": "Personal service is stopping"})
                    return
                if self.path in {"/api/goal-review", "/api/goal-progress", "/api/goal-assignment", "/api/goal-submit"}:
                    # Plane calls may be slow. Keep the local service lock free for chat and state.
                    session = self.session()
                    if session is None or not hmac.compare_digest(self.headers.get("X-CSRF-Token", ""), session["csrf"]):
                        self.respond(403, {"error": "Current personal session and CSRF token required"})
                        return
                    action = self.path.removeprefix("/api/goal-")
                    if action == "submit":
                        try:
                            result = runtime.selected_goals.submit(data["requestId"], data["projectionJson"], data["digest"], data.get("files"))
                        except (ValueError, KeyError) as error:
                            raise PersonalChatError("WISH_SELECTION_INVALID", str(error)) from None
                    else:
                        body = {"revision": data["revision"], "language": data.get("language", "zh"),
                                "imageIds": data.get("imageIds", [])} if action == "review" else None
                        result = runtime.selected_goals.follow(data["requestId"], action, body)
                    self.respond(200, result)
                    return
                if self.path == "/api/model/catalog":
                    session = self.session()
                    if session is None or not hmac.compare_digest(self.headers.get("X-CSRF-Token", ""), session["csrf"]):
                        self.respond(403, {"error": "Current personal session and CSRF token required"})
                        return
                    try:
                        from secretary.models.catalog import list_models
                        self.respond(200, list_models(runtime.settings, data))
                    except ValueError as error:
                        self.respond(422, {"code": "MODEL_CATALOG_UNAVAILABLE", "message": str(error)})
                    return
                with lock:
                    if stop.is_set():
                        self.respond(503, {"error": "Personal service is stopping"})
                        return
                    if self.path in {"/api/login", "/api/attach"}:
                        attaching = self.path == "/api/attach"
                        if not attaching: attempts += 1
                        valid = self.local_request() and hmac.compare_digest(str(data.get("token", "")), attach_token) if attaching else bool(pairing) and attempts <= 5 and time.monotonic() <= pairing_expiry and hmac.compare_digest(str(data.get("code", "")), pairing)
                        if not valid:
                            self.respond(401, {"error": "Pairing code invalid or expired; restart to request a new code"})
                            return
                        if not attaching: pairing = ""
                        self.respond(200, {"csrf": self.new_session()["csrf"]})
                        return
                    session = self.session()
                    if session is None or not hmac.compare_digest(self.headers.get("X-CSRF-Token", ""), session["csrf"]):
                        self.respond(403, {"error": "Current personal session and CSRF token required"})
                        return
                    if self.path == "/api/pairing":
                        # Explicitly pair another UI without restarting this Worker or reusing a session.
                        pairing = secrets.token_urlsafe(24)
                        pairing_expiry = time.monotonic() + 300
                        attempts = 0
                        result = {"code": pairing, "expiresIn": 300}
                    elif self.path in {"/api/model/login", "/api/model/cancel", "/api/model/disconnect", "/api/model/import", "/api/run/control", "/api/run/events", "/api/run/interactions", "/api/run/file-intents", "/api/run/reconcile", "/api/run/message", "/api/file/diff", "/api/file/restore"}:
                        try:
                            if self.path == "/api/model/login":
                                if not self.local_request():
                                    raise ValueError("请在秘书主机打开本机界面登录；远程浏览器不能使用秘书的回环回调。")
                                result = runtime.settings.connections.begin_login()
                            elif self.path == "/api/model/cancel":
                                result = runtime.settings.connections.cancel_login()
                            elif self.path == "/api/model/disconnect":
                                result = runtime.settings.connections.disconnect(data.get("id"), data.get("version"))
                            elif self.path == "/api/model/import":
                                result = runtime.settings.connections.import_metadata(data)
                            elif self.path == "/api/run/message":
                                result = runtime.runs.for_message(data.get("messageId"))
                            elif self.path == "/api/run/control":
                                result = runtime.runs.control(data)
                            elif self.path == "/api/run/reconcile":
                                result = runtime.runs.reconcile(data)
                            elif self.path == "/api/run/file-intents":
                                result = runtime.runs.file_intents(data.get("runId"))
                            elif self.path == "/api/run/interactions":
                                result = runtime.runs.interaction_history(data.get("runId"))
                            elif self.path == "/api/file/diff":
                                from secretary.assistant.files import operation_diff
                                result = operation_diff(runtime.store, runtime.settings.directory, data.get("id"))
                            elif self.path == "/api/file/restore":
                                from secretary.assistant.files import restore_from_receipt
                                result = restore_from_receipt(runtime, data.get("id"), data.get("requestId"))
                            else:
                                result = runtime.runs.events(data.get("runId"))
                        except ValueError as error:
                            raise PersonalChatError("SECRETARY_OPERATION_REJECTED", str(error)) from None
                    elif self.path in {"/api/bbs-list", "/api/bbs-detail", "/api/bbs-draft", "/api/bbs-answer"}:
                        from secretary.work.discussions import handle
                        try:
                            result = handle(runtime, self.path.removeprefix("/api/"), data)
                        except PersonalChatError:
                            raise
                        except ValueError as error:
                            raise PersonalChatError("BBS_OPERATION_REJECTED", str(error)) from None
                    elif self.path == "/api/settings":
                        try:
                            result = runtime.settings.save(data)
                            if "knowledgeEnabled" in data or "knowledgeBaseUrl" in data or "knowledgeToken" in data:
                                result = runtime.settings.configure_knowledge(data)
                        except ValueError as error:
                            raise PersonalChatError("SETTINGS_INVALID", str(error)) from None
                    elif self.path == "/api/knowledge/check":
                        try:
                            result = runtime.settings.check_knowledge()
                        except ValueError as error:
                            raise PersonalChatError("KNOWLEDGE_CONNECTION_FAILED", str(error)) from None
                    elif self.path == "/api/settings/check":
                        try:
                            runtime.model("Reply with OK only. Do not use tools or perform any action.")
                        except ValueError as error:
                            raise PersonalChatError("MODEL_CONNECTION_FAILED", str(error)) from None
                        result = {"note": "模型连接正常，可以直接聊天或安排工作。"}
                    elif self.path == "/api/assistant/control":
                        try:
                            result = runtime.settings.pause(data.get("paused"))
                            for identity in list(runtime.runs.active.values()):
                                run = runtime.runs.get(identity)
                                if run.get("state") not in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                                    runtime.runs.event(identity, "automatic-starts-changed", control="pause-automatic" if data["paused"] else "resume-automatic")
                        except ValueError as error:
                            raise PersonalChatError("SETTINGS_INVALID", str(error)) from None
                    elif self.path == "/api/assistant/confirm":
                        try:
                            result = runtime.daily.confirm(data["id"], data["revision"], data["accepted"])
                        except ValueError as error:
                            raise PersonalChatError("CONFIRMATION_INVALID", str(error)) from None
                    elif self.path == "/api/work":
                        result = runtime.create_work(data["title"], data["body"], data.get("planId") or None, data.get("outputPath") or None,
                                                     data.get("images"), data.get("delegateImageIds"))
                    elif self.path in {"/api/platform/connect", "/api/platform/connect-local", "/api/platform/rebind-local", "/api/platform/check", "/api/platform/certificate-rotation", "/api/authorization/decide"}:
                        try:
                            if self.path.endswith("/rebind-local"):
                                if not self.local_request():
                                    raise ValueError("请在秘书所在设备打开本机界面重新配对。")
                                result = runtime.platform_setup.rebind_local(data.get("confirmed"), data.get("expectedAgentId"))
                            elif self.path.endswith("/connect-local"):
                                result = runtime.platform_setup.connect_local(data.get("platform"))
                            elif self.path.endswith("/connect"):
                                result = runtime.platform_setup.connect(data.get("code"))
                            elif self.path.endswith("/check"):
                                result = runtime.platform_setup.check()
                            elif self.path.endswith("/certificate-rotation"):
                                result = runtime.platform_setup.request_certificate_rotation()
                            else:
                                result = runtime.authorizations.decide(data.get("id"), data.get("revision"), data.get("accepted"))
                        except ValueError as error:
                            raise PersonalChatError("PLATFORM_SETUP_REQUIRED", str(error)) from None
                    elif self.path == "/api/chat":
                        if not data.get("requestId"):
                            raise PersonalChatError("CHAT_INVALID_INPUT", "消息缺少提交标识，请刷新页面使用新版客户端。")
                        result = runtime.chat(data.get("workId"), data.get("text"), data["requestId"], data.get("images"), data.get("delegateImageIds"))
                    elif self.path == "/api/backup/restore":
                        try:
                            if data.get("confirmed") is not True:
                                raise ValueError("请先确认恢复范围；当前资料不会被覆盖，旧安排和授权不会启用。")
                            result = runtime.store.restore_backup(data.get("backup"))
                        except ValueError as error:
                            raise PersonalChatError("BACKUP_RESTORE_INVALID", str(error)) from None
                    elif self.path == "/api/draft/change":
                        try:
                            result = runtime.store.change_deleted_draft(data.get("id"), data.get("revision"), data.get("action"), data.get("confirmed"))
                        except ValueError as error:
                            raise PersonalChatError("DRAFT_CHANGED", str(error)) from None
                    elif self.path in {"/api/conversation/page", "/api/conversation/export", "/api/conversation/summary", "/api/conversation/delete", "/api/conversation/project", "/api/memory/delete", "/api/memory/change", "/api/memory/source"}:
                        try:
                            if self.path == "/api/conversation/export":
                                if not self.local_request():
                                    raise ValueError("交互记录只允许在秘书主机的本机浏览器导出。")
                                result = runtime.conversations.export(data.get("id"))
                            elif self.path.endswith("/page"):
                                result = runtime.conversations.page(data.get("id"), data.get("before"))
                            elif self.path.endswith("/summary"):
                                result = runtime.conversations.request_summary(data["id"], data["revision"])
                            elif self.path == "/api/conversation/project":
                                result = runtime.conversations.set_project(data["id"], data["revision"], data.get("name"))
                            elif self.path == "/api/memory/delete":
                                result = runtime.conversations.delete_memory(data["id"], data["revision"])
                            elif self.path == "/api/memory/change":
                                result = runtime.conversations.change_memory(data.get("id"), data.get("revision"), data.get("action"),
                                    data.get("text"), data.get("confirmed"), data.get("projectKey"))
                            elif self.path == "/api/memory/source":
                                result = runtime.conversations.memory_source(data["id"])
                            else:
                                result = runtime.conversations.delete(data["id"], data["revision"], data.get("deleteMemories"))
                        except ValueError as error:
                            raise PersonalChatError("CONVERSATION_INVALID", str(error)) from None
                    elif self.path == "/api/run-work":
                        work = runtime.store.get("work", data["id"])
                        if not work or work["revision"] != data["revision"]:
                            raise PersonalChatError("WORK_CHANGED", "这项工作已变化，请刷新后重新选择。")
                        result = runtime.daily.schedule(work, int(time.time() * 1000), time.tzname[0], execution_mode="IMMEDIATE")
                    elif self.path == "/api/professional/recheck":
                        try:
                            result = runtime.professional.recheck(data.get("id"), data.get("revision"))
                        except ValueError as error:
                            raise PersonalChatError("PROFESSIONAL_RECHECK_FAILED", str(error)) from None
                    elif self.path == "/api/work-trash":
                        work = runtime.store.get("work", data["id"])
                        if not work or work["revision"] != data["revision"]:
                            raise PersonalChatError("WORK_CHANGED", "这项工作已变化，请刷新后再移到已删除列表。")
                        value = {key: value for key, value in work.items() if key not in {"id", "revision"}}
                        value["state"] = "TRASHED"
                        result = runtime.store.put("work", work["id"], value, work["revision"])
                        runtime.daily.dismiss(work["id"])
                    elif self.path == "/api/work-restore":
                        work = runtime.store.get("work", data["id"])
                        if not work or work["state"] != "TRASHED" or work["revision"] != data["revision"]:
                            raise PersonalChatError("WORK_CHANGED", "这项工作已恢复或发生变化，请刷新后查看。")
                        result = runtime.report_work(work, "DRAFT", "RESTORED", "已恢复工作，可直接处理或重新安排。")
                    elif self.path == "/api/work-delete":
                        try:
                            result = runtime.conversations.delete_work(data.get("id"), data.get("revision"), data.get("deleteMemories"))
                        except ValueError as error:
                            raise PersonalChatError("WORK_DELETE_NOT_READY", str(error)) from None
                    elif self.path == "/api/enable":
                        if type(data.get("enabled")) is not bool:
                            raise ValueError()
                        result = runtime.enable(data["enabled"])
                    elif self.path == "/api/schedule":
                        result = runtime.schedule(data["workId"], data["dueMs"], data["revision"], data.get("timeZone", "UTC"))
                    elif self.path == "/api/business-permissions":
                        result = BusinessActions(runtime).permissions()
                    elif self.path == "/api/business-questions":
                        result = BusinessActions(runtime).questions(data["permissionId"], data["planId"])
                    elif self.path == "/api/business-action":
                        result = BusinessActions(runtime).queue(data)
                    elif self.path == "/api/business-action-status":
                        result = BusinessActions(runtime).status(data["requestId"])
                    elif self.path == "/api/queue-action":
                        result = runtime.queue_action(data["grantId"])
                    elif self.path == "/api/questions":
                        result = runtime.questions(data["planId"], data.get("answerImages"))
                    elif self.path == "/api/goal-preview":
                        result = runtime.selected_goals.preview(data["selectedGoal"], data.get("necessaryContext", ""),
                            data.get("acceptance", ""), data.get("workId"), data.get("attachments"))
                    elif self.path == "/api/goal-receipt":
                        result = runtime.selected_goals.query(data["requestId"])
                    elif self.path == "/api/goal-answer":
                        result = runtime.selected_goals.follow(data["requestId"], "answer",
                            {"revision": data["revision"], "questionId": data["questionId"],
                             "requestId": data["replyId"], "body": data["body"], "images": validated(data.get("images"))})
                    elif self.path == "/api/wish-notice/read":
                        try:
                            result = wish_watch.mark_read(data["requestId"], data["revision"])
                        except ValueError as error:
                            raise PersonalChatError("WISH_NOTICE_CHANGED", str(error)) from None
                    elif self.path == "/api/goal-assign":
                        result = runtime.selected_goals.follow(data["requestId"], "assign",
                            {key: data[key] for key in ("revision", "adviceId", "projectId", "confirmed")})
                    elif self.path == "/api/question-preview":
                        result = runtime.question_projection(data["questionId"], data["requestVersion"], data["rawAnswer"], data.get("selectedGoal", ""), data.get("necessaryContext", ""), images=data.get("images"))
                    elif self.path == "/api/question-reply":
                        result = runtime.queue_question_reply(data["grantId"], data["projectionJson"], data["digest"])
                    elif self.path == "/api/policy":
                        result = runtime.save_policy(data["id"], data["revision"], data["originalText"], data["grantId"], data.get("confirmed"), data.get("deny"), data.get("expiresAt"))
                    elif self.path == "/api/cancel" and data.get("kind") in {"work", "policy"}:
                        result = runtime.store.cancel_record(data["kind"], data["id"], data["revision"])
                        if data["kind"] == "work": runtime.daily.dismiss(data["id"])
                    elif self.path == "/api/record" and data.get("kind") in {"draft", "template", "todo"}:
                        result = runtime.store.put(data["kind"], data["id"], data["data"], data["revision"])
                    elif self.path == "/api/delete-draft":
                        result = runtime.store.delete_draft(data["id"], data["revision"])
                    else:
                        self.respond(404, {"error": "Unknown personal route"})
                        return
                    self.respond(200, result)
            except PersonalChatError as error:
                self.respond(422, {"code": error.code, "message": str(error)})
            except PlatformError as error:
                message = "专业平台尚未连接。日常聊天和本机工作仍可使用；如需专业平台功能，请在启动时使用平台提供的连接信息。" if error.status == "PLATFORM_NOT_CONNECTED" else "专业平台没有接受这次请求。请在高级功能中检查平台连接和权限；日常助理不需要这些配置。"
                self.respond(422, {"code": "PLATFORM_REQUEST_FAILED", "message": message})
            except Exception:
                messages = {"/api/schedule": "安排未保存：请选择一项工作和未来时间。若工作刚被修改，请刷新后重新安排。",
                    "/api/record": "资料未保存：内容需要是有效的 JSON 对象；若版本已变化，请重新打开资料后保存。",
                    "/api/delete-draft": "草稿未删除：可能已被修改或删除，请刷新资料列表再操作。",
                    "/api/chat": "对话未开始：请打开“设置”检查模型连接，再重新发送。若仍失败，请重启个人服务以加载新版本。"}
                self.respond(422, {"code": "OPERATION_NOT_COMPLETED", "message": messages.get(self.path, "这次操作未完成。请刷新当前列表后重试；需要继续时，界面会列出具体待确认内容。")})

    def tick():
        while not stop.wait(5):
            with lock:
                if stop.is_set(): break
                try:
                    runtime.tick()
                    if runtime.enabled: runtime.background_error = None
                except Exception as error:
                    runtime.enabled = False
                    runtime.background_error = {"code": "BACKGROUND_PROCESSING_FAILED", "type": type(error).__name__,
                                                "message": "后台处理发生异常，已停止本地平台操作；这不表示平台撤销了进程授权。"}
                    try:
                        runtime.report_background_error()
                    except Exception:
                        print("Background processing failed and work reports could not be saved. Local processing is paused; inspect private storage and platform receipts.", flush=True)

    wish_watch = WishWatch(runtime.selected_goals, runtime.store, stop)
    def watch_wishes():
        while not stop.wait(10):
            if not runtime.platform_setup.pairing_lock.acquire(blocking=False):
                continue
            try:
                wish_watch.poll()
            except Exception:
                print("Wish reminders could not be updated; original platform records are unchanged.", flush=True)
            finally:
                runtime.platform_setup.pairing_lock.release()

    class IPv6Server(ThreadingHTTPServer):
        address_family = socket.AF_INET6
    server = (IPv6Server if ":" in host else ThreadingHTTPServer)((host, port), Handler)
    if local_attach:
        write_private(attach_path, {"origin": origin, "token": attach_token})
    print(f"Personal UI: {origin}", flush=True)
    if local_attach:
        print("Local loopback access connects automatically; no pairing code is required.", flush=True)
    else:
        print(f"One-time pairing code (5 minutes): {pairing}", flush=True)
    thread = threading.Thread(target=tick, daemon=True)
    watcher = threading.Thread(target=watch_wishes, daemon=True)
    thread.start()
    watcher.start()
    try:
        warm_worker()
        if open_browser and desktop_session_available():
            def launch_browser():
                try:
                    opened = webbrowser.open(origin, new=2)
                except Exception:
                    opened = False
                if not opened:
                    print(f"Could not open a browser. Open Personal UI manually: {origin}", flush=True)
            threading.Thread(target=launch_browser, daemon=True).start()
        elif open_browser:
            print("No desktop session detected; automatic browser opening skipped. Use the Personal UI address above.", flush=True)
        server.serve_forever()
    finally:
        stop.set()
        # Release the HTTP listener before waiting for background cleanup.
        # Cleanup errors must never leave the listening socket open.
        server.server_close()
        try:
            runtime.cancel()
            close_workers()
            thread.join(timeout=25)
            watcher.join(timeout=20)
            if not thread.is_alive() and not watcher.is_alive() and lock.acquire(timeout=1):
                try:
                    if not runtime.daily.busy:
                        runtime.store.close()
                finally:
                    lock.release()
        finally:
            if local_attach:
                attach_path.unlink(missing_ok=True)
