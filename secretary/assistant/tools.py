"""Closed daily tools. No shell, authenticated browser, payment or publishing tools."""

import hashlib
import json
from pathlib import Path
import re
import os
from secretary.assistant.local_files import file_tools
from secretary.knowledge_support import KnowledgeError
from secretary.models.corps import read_content
from secretary.models.corps import operation as corps_operation


SEARCH_ENGINES = ("duckduckgo", "yahoo", "google", "reddit", "grepapp", "wikipedia")
SENSITIVE_DIRECTORIES = {".ssh", ".aws", ".codex", ".agents"}
SENSITIVE_FILES = {".env", "credentials", "auth.json", "id_rsa", "id_ed25519"}


class ConfirmationRequired(Exception):
    def __init__(self, message, action):
        super().__init__(message)
        self.action = action


def fetch_page(url, *, expected=None):
    return read_content("page", expected=expected, url=url)


def explicit_paths(text):
    text = re.sub(r"https?://\S+", "", text)
    return [match.rstrip(".,;，。；）)") for match in re.findall(r"(?:[A-Za-z]:[\\/][^\s\"<>|，。；]+|(?<![:/])/(?!/)[^\s\"<>|，。；]+)", text)]


def explicit_file_write(text, output_path=False):
    """Require a user file request, rather than treating a writable root as one."""
    for clause in reversed(re.split(r"[\n。！？!?]", text)):
        if re.search(r"不要|不用|別再|別還原|别再|别还原|唔好|停止|取消|不要作成|作成しない|保存しない|\b(?:do not|don't|never|stop)\b", clause, re.I) and re.search(r"文件|檔案|原檔|原件|文档|保存|写|修改|编辑|修订|创建|還原|还原|file|save|write|edit|modify|restore|ファイル|保存|作成|編集", clause, re.I):
            return False
    if output_path:
        return True
    for clause in reversed(re.split(r"[\n。！？!?]", text)):
        if re.search(r"^(?:请|麻烦|请问|想知道|我想知道|我想了解|能否|可以)?(?:告诉我|解释|说明|教我|如何|怎么|怎样)|^(?:how|what|explain)\b", clause.strip(), re.I):
            continue
        operation = re.search(r"保存|另存|存入|写入|写到|写进|创建|新建|生成|导出|输出|整理到|修改|编辑|修订|恢复|還原|还原|\b(?:save|store|write|create|generate|export|edit|modify|update|restore)\b|保存|作成|書き出|編集", clause, re.I)
        destination = re.search(r"文件|檔案|原檔|原件|文档|文書|报告|报表|日报|周报|表格|磁盘|路径|副本|\.(?:md|txt|csv|json|yaml|yml|toml|py|js|java|ts)\b|\b(?:file|document|report|spreadsheet|readme)\b|ファイル|文書", clause, re.I)
        if operation and destination:
            return True
    return False


class DailyTools:
    def __init__(self, settings, user_text, output_path=None, store=None, user_message=None, file_request_text=None):
        self.settings = settings
        self.store = store
        self.user_message = user_message if isinstance(user_message, str) else user_text
        self.request_text = file_request_text if isinstance(file_request_text, str) else self.user_message
        self.explicit_output_path = bool(output_path)
        self.selected = {Path(item).expanduser().resolve() for item in explicit_paths(user_text)}
        if output_path: self.selected.add(Path(output_path).expanduser().resolve())
        self.written, self.sources = [], []
        self.knowledge_counts = {"search": 0, "read": 0, "searchChars": 0, "readChars": 0}
        from secretary.assistant.files import SafeFiles
        self.files = SafeFiles(self)

    def knowledge(self, action):
        if not self.settings.value.get("knowledgeEnabled", False):
            raise KnowledgeError("知识库功能未启用，未执行知识库操作。")
        if not self.settings.knowledge_available():
            raise KnowledgeError("Knowledge Base package is unavailable.")
        from knowledge.tools import perform
        return perform(self, action)

    def path(self, action, approved=False):
        raw = action.get("path")
        if not isinstance(raw, str) or not raw or len(raw) > 4096:
            raise ValueError("请指定要处理的文件位置。")
        if os.name == "nt" and (raw.startswith(chr(92) * 2) or raw.startswith("//")):
            raise ValueError("日常文件工具仅支持本机普通路径，不访问网络共享或 Windows 设备路径。")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            raise ValueError("文件位置需要使用完整路径。")
        path = path.resolve()
        private_roots = {self.settings.directory.parent.resolve(), (Path.home() / ".aiw-personal").resolve()}
        if any(path == private or path.is_relative_to(private) or private.is_relative_to(path) for private in private_roots):
            raise ValueError("秘书的密钥、会话和私库不能通过日常文件工具访问。")
        if path == Path(path.anchor) or path == Path.home().resolve():
            raise ValueError("请指定具体文件，不能对整个磁盘或用户目录执行此操作。")
        roots = [Path(root).resolve() for root in self.settings.value.get("roots", [])]
        allowed = path in self.selected or any(path.is_relative_to(root) for root in roots)
        code_file = path.suffix.lower() in {".exe", ".dll", ".ps1", ".bat", ".cmd", ".sh", ".py", ".js", ".java", ".go", ".ts"}
        sensitive = any(part.lower() in SENSITIVE_DIRECTORIES for part in path.parts) or path.name.lower() in SENSITIVE_FILES
        if not approved and (not allowed or sensitive or action["action"] == "write_file" and code_file):
            raise ConfirmationRequired("这项文件操作超出日常授权范围，请确认具体文件及内容。", {**action, "path": str(path)})
        return path

    def perform(self, action, approved=False):
        kind = action.get("action")
        if kind == "pc_status":
            if set(action) != {"action"}:
                raise ValueError("电脑状态查询不接受路径或命令。")
            if not approved:
                raise ConfirmationRequired(
                    "允许本次读取系统版本、逻辑处理器数量、内存和系统盘容量？结果会保存到私人运行记录，并交给当前模型。",
                    {"action": "pc_status"})
            from secretary.assistant.pc import pc_status
            return pc_status()
        if kind in {"knowledge_search", "knowledge_read", "knowledge_save_note", "knowledge_note_status"}:
            return self.knowledge(action)
        if kind in {"create_file", "write_file", "prepare_edit", "apply_edit", "restore_file"} and not approved and not explicit_file_write(
                self.request_text + "\n" + self.user_message, self.explicit_output_path):
            return {"status": "NOT_EXECUTED", "note": "A request to write a file could not be confirmed. Answer in the conversation if no file is needed; otherwise ask the user to clarify."}
        if kind in {"read_file", "write_file", "create_file", "prepare_edit", "apply_edit", "restore_file"}:
            return self.files.perform(action, approved)
        if kind in {"list_files", "search_files"}:
            return self.scan_files(action, approved)
        if kind == "search":
            return self.search(action, approved)
        if kind == "read_url":
            result = fetch_page(action.get("url", ""), expected=getattr(self, "corps_location", None))
            self.sources.append(result["url"])
            return result
        if kind != "delete_file":
            if kind in {"payment", "publish", "command"}:
                raise ValueError("当前没有连接付款、发布或命令执行工具。这项操作未执行，请选择对应服务后单独授权。")
            raise ValueError("模型请求了不支持的操作，这项操作未执行。")
        path = self.path(action, approved or kind == "delete_file")
        if kind == "delete_file":
            if not path.is_file() or path.stat().st_size > 16_000_000:
                raise ValueError("仅支持删除明确选择的、不超过 16 MB 的单个文件。")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if not approved:
                raise ConfirmationRequired("将不可恢复地删除这个文件，请确认。", {"action": kind, "path": str(path), "expectedDigest": digest})
            if action.get("expectedDigest") != digest:
                raise ValueError("待删除文件已变化，请重新核对后确认。")
            path.unlink()
            return {"path": str(path), "deleted": True}

    def scan_files(self, action, approved):
        limit = action.get("limit", 20)
        if type(limit) is not int or not 1 <= limit <= 30:
            raise ValueError("返回条数须为 1 至 30。")
        root = self.path(action, approved)
        library = file_tools(getattr(self, "corps_location", None))

        def allowed(path):
            name = path.name.lower()
            return (name not in SENSITIVE_DIRECTORIES and name not in SENSITIVE_FILES
                    and name != ".git" and not name.startswith((".env.", ".aiw-draft-"))
                    and not (name.startswith(".") and ".corps-" in name and name.endswith(".bak")))

        if action["action"] == "list_files":
            pattern = action.get("pattern", "*")
            recursive = action.get("recursive", False)
            if not isinstance(pattern, str) or len(pattern) > 256 or type(recursive) is not bool:
                raise ValueError("文件名模式或递归选项无效。")
            entries, truncated = library.list_directory(root, pattern, limit, allowed=allowed, recursive=recursive)
            return {"path": str(root), "entries": entries, "truncated": truncated}
        query = action.get("query")
        if not isinstance(query, str) or not query.strip() or len(query) > 256 or "\n" in query or "\r" in query:
            raise ValueError("请输入 1 至 256 字符的单行搜索内容。")
        matches, truncated = library.search_files(root, query, limit, allowed=allowed)
        return {"path": str(root), "matches": matches, "truncated": truncated}

    def search(self, action, approved):
        query = action.get("query", "")
        if not isinstance(query, str) or not query.strip() or len(query) > 1000:
            raise ValueError("搜索内容为空或过长。")
        site = action.get("site", "")
        if not isinstance(site, str) or site and (len(site) > 253 or not re.fullmatch(
                r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", site, re.I)):
            raise ValueError("站点限制须为域名，例如 docs.python.org。")
        engine = action.get("engine", "duckduckgo")
        if engine not in SEARCH_ENGINES or site and engine != "duckduckgo":
            raise ValueError("请选择支持的搜索来源；站点限制使用 DuckDuckGo。")
        limit = action.get("limit")
        if "limit" in action and (type(limit) is not int or not 1 <= limit <= 20):
            raise ValueError("搜索结果数量须介于 1 和 20。")
        expected = getattr(self, "corps_location", None)
        if not site and engine in {"duckduckgo", "yahoo"}:
            if engine == "yahoo" and not approved:
                raise ConfirmationRequired(f"允许将查询发送给 Yahoo Japan？查询：{query}", dict(action))
            result = read_content("search", expected=expected, query=query, searchEngine=engine)
            if limit is not None:
                result = {**result, "links": result["links"][:limit],
                          "text": "\n".join(result["text"].splitlines()[:limit]) if engine == "duckduckgo" else result["text"]}
        else:
            from secretary.assistant.corps import CorpsNotExecuted

            arguments = {"query": query, "limit": limit or 5}
            if site:
                arguments.update(site=site, limit=min(arguments["limit"], 10))
            else:
                arguments["engine"] = engine
            target = {"kind": "tool", "name": "web-search" if site else "search-engine", "arguments": arguments}
            if not approved:
                domain = f"（限 {site}）" if site else ""
                preview = corps_operation("preview", expected=expected, target=target, trail=[])
                step = preview.get("step")
                if not isinstance(step, dict):
                    raise CorpsNotExecuted(preview.get("rejected") or "Corps 未提供可核对的搜索步骤。")
                raise ConfirmationRequired(f"允许将查询发送给 {engine}{domain}？查询：{query}", {**action, "step": step})
            if not isinstance(action.get("step"), dict):
                raise CorpsNotExecuted("找不到原搜索批准，未发送查询。")
            reply = corps_operation("execute", expected=expected, target=target, trail=[], approved=action["step"])
            if reply.get("rejected"):
                raise CorpsNotExecuted(reply["rejected"])
            result = reply.get("search")
            if not isinstance(result, dict):
                raise ValueError("Corps 未返回完整的搜索结果。")
        self.sources.append(result["url"])
        return result
