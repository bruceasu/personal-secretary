"""One-time daily-assistant settings. Model credentials never enter record exports."""

from pathlib import Path
import os
import urllib.parse

from secretary.storage.private import read_private, write_private
from secretary.models.corps import ENGINE
from secretary.knowledge_support import KNOWLEDGE_AVAILABLE, KnowledgeError, KnowledgeSettings
from secretary.models.credentials import ModelConnections, api_key_environment, missing_api_key_environment


class AssistantSettings:
    def __init__(self, directory, legacy_command=None):
        self.directory = Path(directory)
        self.path = self.directory / "assistant-settings.json"
        self.value = read_private(self.path, {})
        self.legacy_command = legacy_command
        self.value.setdefault("provider", "command" if legacy_command else "openai-agents")
        if self.value.get("provider") == "chat":
            # Keep the existing Chat Completions endpoint and model credentials.
            self.value.update(provider="openai-agents", apiProtocol="chat-completions", authMode="api-key")
        self.connections = ModelConnections(self.directory)
        if "authMode" not in self.value:
            legacy_sdk = self.path.exists() and self.value.get("provider") == "openai-agents" and self.value.get("model")
            self.value["authMode"] = "api-key" if self.value.get("key") or legacy_sdk else ""
            if legacy_sdk and not self.value.get("key"):
                self.value["credentialSource"] = "environment"
        self.knowledge = KnowledgeSettings(self.directory, self.value)

    def public(self):
        return {"engine": ENGINE, "configured": self.configured(), "paused": self.value.get("paused", False),
                "provider": self.value.get("provider", "codex-app-server"), "endpoint": self.value.get("endpoint", ""),
                "apiProtocol": self.value.get("apiProtocol", "responses"),
                "model": self.value.get("model", ""), "hasKey": bool(self.value.get("key")),
                "executable": self.value.get("executable", ""), "effort": self.value.get("effort", ""),
                "roots": self.value.get("roots", []), "scope": "daily-assistant-v1",
                "knowledge": self.knowledge.public(), "authMode": self.value.get("authMode", ""),
                "credentialSource": self.value.get("credentialSource", ""),
                "environmentKeyAvailable": {name: bool(os.environ.get(name, "").strip()) for name in ("OPENAI_API_KEY", "DEEPSEEK_API_KEY")},
                "connectionId": self.value.get("connectionId", ""), "models": self.connections.public()}

    def knowledge_available(self):
        return KNOWLEDGE_AVAILABLE

    def knowledge_client(self):
        if not KNOWLEDGE_AVAILABLE:
            raise KnowledgeError("Knowledge Base package is unavailable.")
        return self.knowledge.client()

    def knowledge_connection(self):
        if not KNOWLEDGE_AVAILABLE:
            raise KnowledgeError("Knowledge Base package is unavailable.")
        return self.knowledge.connection()

    def trusted_knowledge_url(self, value):
        if not KNOWLEDGE_AVAILABLE:
            return None
        return self.knowledge.trusted_url(value)

    def configure_knowledge(self, data):
        if not KNOWLEDGE_AVAILABLE:
            self.value["knowledgeEnabled"] = False
            write_private(self.path, self.value)
            self.knowledge.bind(self.value)
            return self.public()
        self.knowledge.configure(data)
        return self.public()

    def check_knowledge(self):
        if not KNOWLEDGE_AVAILABLE:
            return {"available": False, "enabled": False}
        return self.knowledge.check()

    def configured(self):
        if self.value.get("provider") == "codex-app-server":
            return True  # Installation and login are checked only on an explicit model call.
        if self.value.get("provider") == "openai-agents":
            return bool(self.value.get("model") and self.value.get("authMode") in {"api-key", "chatgpt"}
                        and (self.value.get("connectionId") or self.value.get("key") or
                             self.value.get("credentialSource") == "environment" and os.environ.get(api_key_environment(self.value.get("endpoint")), "").strip()))
        return bool(self.legacy_command or self.value.get("command") or
                    self.value.get("endpoint") and self.value.get("model"))

    def save(self, data):
        provider = data.get("provider", self.value.get("provider", "openai-agents"))
        value = {"provider": provider, "paused": self.value.get("paused", False), **{
            key: self.value[key] for key in ("knowledgeEnabled", "knowledgeBaseUrl", "knowledgeCredentialRef", "knowledgeServiceId", "knowledgePublicBaseUrl", "knowledgeCapabilities") if key in self.value}}
        if provider == "openai-agents":
            protocol = data.get("apiProtocol", self.value.get("apiProtocol", "responses"))
            if protocol not in {"responses", "chat-completions"}:
                raise ValueError("请选择 Responses 或 Chat Completions 协议。")
            value["apiProtocol"] = protocol
            endpoint = str(data.get("endpoint", "")).strip().rstrip("/")
            if not endpoint:
                endpoint = "https://api.openai.com/v1"
            parsed = urllib.parse.urlsplit(endpoint)
            if parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.hostname or (
                    parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"})):
                raise ValueError("模型服务地址须使用 HTTPS；本机模型服务可使用 HTTP。不要把密钥放进地址。")
            model = str(data.get("model", "")).strip()
            if not model or len(model) > 200:
                raise ValueError("请填写模型服务提供的模型名称。")
            key = data.get("key") or (self.value.get("key", "") if endpoint == self.value.get("endpoint") else "")
            if not isinstance(key, str) or len(key) > 4096 or "\n" in key or "\r" in key:
                raise ValueError("模型密钥格式不正确。")
            value.update(endpoint=endpoint, model=model, key=key)
            mode = data.get("authMode", self.value.get("authMode", ""))
            if mode not in {"api-key", "chatgpt"}:
                raise ValueError("请明确选择使用 ChatGPT 套餐登录或 API Key。")
            if mode == "chatgpt" and protocol != "responses":
                raise ValueError("ChatGPT 登录连接使用 Responses 协议，请勿用于 Chat Completions。")
            source = data.get("credentialSource", self.value.get("credentialSource", ""))
            if source not in {"", "environment"}:
                raise ValueError("请选择有效的 API Key 来源。")
            identity = data.get("connectionId") if "connectionId" in data else self.value.get("connectionId")
            if mode == "api-key" and source == "environment":
                if not os.environ.get(api_key_environment(endpoint), "").strip():
                    raise ValueError(missing_api_key_environment(endpoint))
                identity = None
                key = ""
                value.pop("key", None)
                value["credentialSource"] = "environment"
            if mode == "api-key" and data.get("key"):
                if source == "environment":
                    raise ValueError("请选择环境变量或填写 API Key，不要同时使用。")
                identity = self.connections.create_api_key(data["key"], endpoint)["id"]
            if identity:
                value.update(self.connections.binding(identity, mode))
                value.pop("key", None)
            elif mode == "api-key" and value.get("credentialSource") == "environment":
                value["credentialSource"] = "environment"
            elif mode == "chatgpt" or not key:
                raise ValueError("请先登录并选择本机连接，或填写 API Key。")
            value["authMode"] = mode
        elif provider == "codex-app-server":
            executable = data.get("executable", "")
            if not isinstance(executable, str) or len(executable) > 4096 or any(c in executable for c in "\x00\n\r"):
                raise ValueError("Codex 程序路径不正确，请选择已安装的 codex.exe 或留空使用系统 Codex。")
            model = str(data.get("model", "")).strip()
            if len(model) > 200:
                raise ValueError("模型名称过长。")
            value.update(executable=executable.strip(), model=model)
        elif provider == "command":
            command = data.get("command") or self.value.get("command") or self.legacy_command
            if not isinstance(command, list) or not command or len(command) > 32 or any(not isinstance(item, str) or not item or len(item) > 4096 for item in command):
                raise ValueError("自定义模型程序需要有效的程序路径和参数列表。")
            value["command"] = command
        else:
            raise ValueError("请选择可用的模型连接方式。")
        effort = data.get("effort", "")
        if effort not in {"", "none", "minimal", "low", "medium", "high", "xhigh", "max"}:
            raise ValueError("请选择可用的推理强度。")
        value["effort"] = effort
        roots = data.get("roots", [])
        if not isinstance(roots, list) or len(roots) > 16:
            raise ValueError("最多选择 16 个资料目录。")
        value["roots"] = []
        for root in roots:
            path = Path(root).expanduser()
            if not path.is_absolute() or path.resolve() == Path(path.anchor):
                raise ValueError("资料目录需要是具体的绝对路径，不能授权整个磁盘。")
            resolved = path.resolve()
            if resolved == Path.home().resolve() or resolved == self.directory.resolve() or self.directory.resolve().is_relative_to(resolved):
                raise ValueError("请选择具体资料目录，不要授权整个用户目录或秘书私库。")
            value["roots"].append(str(resolved))
        write_private(self.path, value)
        self.value = value
        self.knowledge.bind(self.value)
        return self.public()

    def pause(self, paused):
        if type(paused) is not bool:
            raise ValueError("暂停状态不正确。")
        value = {**self.value, "paused": paused}
        write_private(self.path, value)
        self.value = value
        self.knowledge.bind(self.value)
        return self.public()
