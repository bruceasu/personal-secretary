"""Start the independent personal secretary service."""

from __future__ import annotations

from env_config import load_program_env

load_program_env(__file__)

import argparse
import atexit
import getpass
import hashlib
import json
import os
import socket
from pathlib import Path
from secretary.platform.client import LocalPlatform, PlatformClient, PlatformError
from secretary.runtime import Runtime
from secretary.storage.private import PrivateProcessLock, read_private, write_private
from secretary.storage.sqlite import SQLiteStore
from secretary.web import serve


def main():
    parser = argparse.ArgumentParser(description="Independent personal-secretary Worker")
    parser.add_argument("--owner-id", default=os.environ.get("AIW_PERSONAL_OWNER_ID"), help="Optional professional platform owner")
    parser.add_argument("--worker-id", default=os.environ.get("AIW_PERSONAL_WORKER_ID"), help="Optional professional platform Worker")
    parser.add_argument("--platform", default=os.environ.get("AIW_PERSONAL_PLATFORM"), help="Optional professional platform origin")
    parser.add_argument("--data-root", type=Path, default=Path.home() / ".aiw-personal")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--public-origin")
    parser.add_argument("--allow-loopback-http", action="store_true")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open the personal UI")
    parser.add_argument("--no-desktop-pet", action="store_true", help=argparse.SUPPRESS)  # Kept for existing callers.
    args = parser.parse_args()
    profile_path = args.data_root.expanduser() / "connection.json"
    try:
        profile = read_private(profile_path, {})
    except (OSError, ValueError):
        raise SystemExit("无法读取已保存的连接设置。请检查个人数据目录的访问权限，不要删除私人数据库。") from None
    local_identity = hashlib.sha256((getpass.getuser() + "\n" + socket.gethostname()).encode()).hexdigest()[:16]
    owner = args.owner_id or profile.get("ownerId") or "local-" + local_identity
    worker = args.worker_id or profile.get("agentId") or "personal-agent"
    platform_url = args.platform or (profile.get("platform") if profile.get("agentId") else None)
    credential = os.environ.get("AIW_AGENT_CREDENTIAL") or (profile.get("credential", "") if profile.get("agentId") else "")
    command = json.loads(os.environ["AIW_PERSONAL_MODEL_COMMAND"]) if os.environ.get("AIW_PERSONAL_MODEL_COMMAND") else None
    if command is not None and (not isinstance(command, list) or not command or any(not isinstance(item, str) or not item for item in command)):
        raise ValueError("Model command must be an explicit nonempty argv JSON array")
    store = SQLiteStore(args.data_root, owner, worker)
    instance = PrivateProcessLock(store.path.parent / "service.lock")
    try:
        instance.acquire()
    except OSError:
        store.close()
        raise SystemExit("这份秘书数据已有服务在运行，或私库目录不能锁定。请连接已有服务；如需重启，请先关闭原服务。") from None
    atexit.register(instance.release)
    platform = LocalPlatform()
    if platform_url and credential and store.replacement_connection() is None and not (store.path.parent / "local-rebind.json").exists():
        connection_profile = profile.get("profile", "LOCAL")
        client_cert = os.environ.get("AIW_AGENT_CLIENT_CERT") or profile.get("clientCert")
        client_key = os.environ.get("AIW_AGENT_CLIENT_KEY") or profile.get("clientKey")
        server_ca = os.environ.get("AIW_AGENT_SERVER_CA") or profile.get("serverCa")
        allow_http = connection_profile == "LOCAL" and (args.allow_loopback_http or profile.get("allowLoopbackHttp", False) and platform_url == profile.get("platform"))
        try:
            connected = PlatformClient(platform_url, worker, credential, allow_http, client_cert, client_key, server_ca)
            platform = connected
            if args.platform or args.owner_id or args.worker_id:
                identity = connected.request("/sessions", {"agentBoot": connected.boot})
                if identity.get("ownerId") != owner or identity.get("agentId") != worker:
                    raise SystemExit("平台返回的身份与所选个人数据身份不一致，已停止启动。请使用平台提供的正确连接信息。")
                connected.session_started = True
                write_private(profile_path, {"ownerId": owner, "agentId": worker, "platform": platform_url,
                    "credential": credential, "profile": connection_profile, "clientCert": client_cert, "clientKey": client_key, "serverCa": server_ca})
        except PlatformError as error:
            platform = LocalPlatform()
            print(f"专业平台暂未连接（{error.status}）。本机日常助理仍可使用；专业功能请检查平台身份和凭证。", flush=True)
        except ValueError:
            platform = LocalPlatform()
            print("专业平台连接设置不完整或地址不符合要求。本机日常助理仍可使用；专业连接可稍后重新配置。", flush=True)
    print("秘书已启动。首次使用请在“设置”连接模型；以后会恢复设置，无需再次启用日常工作。", flush=True)
    try:
        runtime = Runtime(store, platform, command)
    except (OSError, ValueError):
        store.close()
        raise SystemExit("无法读取个人设置或恢复私人状态。请检查个人数据目录的访问权限；不要删除私人数据库。") from None
    if not profile.get("ownerId") and not profile.get("workerId"):
        write_private(profile_path, {"ownerId": owner, "workerId": worker})
    try:
        serve(runtime, args.host, args.port, args.public_origin, open_browser=not args.no_browser)
    finally:
        instance.release()


if __name__ == "__main__":
    main()
