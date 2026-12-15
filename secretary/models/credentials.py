"""Secretary UI facade for the connection store owned by Corps."""
from __future__ import annotations

import os
from pathlib import Path
import urllib.parse


class ModelAuthRequired(ValueError):
    """Authentication cannot be repaired by retrying a task or its tools."""


def endpoint(value):
    value = (value or "https://api.openai.com/v1").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(value)
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"})):
        raise ValueError("模型地址必须使用 HTTPS；本机回环服务可使用 HTTP。")
    return value


def api_key_environment(base_url):
    host = urllib.parse.urlsplit(endpoint(base_url)).hostname
    return "DEEPSEEK_API_KEY" if host == "api.deepseek.com" else "OPENAI_API_KEY"


def missing_api_key_environment(base_url):
    return ("秘书进程中没有 " + api_key_environment(base_url)
            + "。请在秘书程序目录的 .env 或启动环境中设置该变量后重启秘书服务，或选择本机保存的连接。"
              "“检查已保存的模型配置”只检查之前保存的设置。")


def provider_config(settings, connections, legacy_command=None):
    provider = settings.get("provider")
    if provider == "command":
        return {"provider": provider, "command": settings.get("command") or legacy_command, "cwd": os.getcwd()}
    if provider == "codex-app-server":
        executable = settings.get("executable") or os.environ.get("AIW_CODEX_PATH")
        if executable and os.path.dirname(executable) and not os.path.isabs(executable):
            executable = os.path.abspath(executable)
        return {"provider": provider, "model": settings.get("model"), "effort": settings.get("effort"),
                "executable": executable}
    config = {name: settings[name] for name in ("model", "effort", "authMode", "apiProtocol",
              "endpoint", "connectionId", "connectionVersion") if name in settings}
    config["directory"] = str(connections.directory)
    if not config.get("connectionId") and config.get("authMode") != "chatgpt":
        config["key"] = settings.get("key") or (os.environ.get(api_key_environment(config.get("endpoint")), "").strip()
            if settings.get("credentialSource") == "environment" else "")
    return config


class ModelConnections:
    def __init__(self, directory):
        self.directory = Path(directory).resolve()

    def _call(self, method, *args):
        from secretary.models.corps import model_control
        return model_control(self.directory, method, *args)

    def public(self):
        try:
            return self._call("public")
        except (OSError, ValueError) as error:
            return {"connections": [], "persistentOAuth": False, "error": str(error)}

    def create_api_key(self, key, base_url, label="API Key"):
        return self._call("create_api_key", key, base_url, label)

    def binding(self, identity, kind):
        return self._call("binding", identity, kind)

    def catalog(self, data, saved):
        return self._call("catalog", data, saved)

    def disconnect(self, identity, version):
        return self._call("disconnect", identity, version)

    def begin_login(self):
        return self._call("begin_login")

    def cancel_login(self):
        from secretary.models.corps import cancel_model_login
        return cancel_model_login(self.directory)

    def import_metadata(self, data):
        return self._call("import_metadata", data)
