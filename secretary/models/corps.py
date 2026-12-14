"""Transport to the user's local Corps checkout. No private Python path changes."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


ENGINE = "corps-v1"
LIMIT = 2 * 1024 * 1024
BRIDGE = Path("src") / "secretary_bridge.py"


def project_root():
    configured = os.environ.get("AIW_CORPS_HOME", "").strip()
    if configured:
        root = Path(configured)
        if not root.is_absolute() or not (root / BRIDGE).is_file():
            raise ValueError("AIW_CORPS_HOME 须指定包含 src/secretary_bridge.py 的项目绝对路径。未改用其他目录。")
        return root.resolve()
    # A frozen service's __file__ points inside its bundle, not at the application folder.
    secretary = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
                 else Path(__file__).resolve().parents[2])
    aiw_de = secretary.parent
    for root in (aiw_de.parent / "corps", secretary.parent / "corps"):
        if (root / BRIDGE).is_file():
            return root.resolve()
    raise ValueError("在 aiw-de 和个人秘书的同级目录均未找到 corps/src/secretary_bridge.py。请设置 AIW_CORPS_HOME。")


def location(expected=None):
    root = project_root()
    venv = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    configured = os.environ.get("AIW_CORPS_PYTHON", "").strip()
    python = Path(configured) if configured else venv
    if not configured and not venv.is_file() and not getattr(sys, "frozen", False):
        python = Path(sys.executable)
    if (not python.is_absolute() or not python.is_file()
            or getattr(sys, "frozen", False) and python.samefile(sys.executable)):
        raise ValueError("找不到 Corps 的 Python 解释器。请设置 AIW_CORPS_PYTHON 的绝对路径或在项目中准备 .venv。")
    # Do not follow a venv Python symlink to a different environment.
    identity = hashlib.sha256((os.path.normcase(root) + "\0" + os.path.normcase(python)).encode()).hexdigest()
    if expected and identity != expected:
        raise ValueError("本次运行的 Corps 项目或解释器已变化。请恢复原位置，或新建请求。未启动其他程序。")
    return root, python, identity


def launch(expected=None):
    root, python, _ = location(expected)
    entry = root / BRIDGE
    # Do not pass the secretary's model keys, platform credentials, PYTHONPATH or startup hooks.
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "HOME", "USERPROFILE",
               "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES",
               "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "CORPS_CONFIG_DIR", "CORPS_TOOLS_DIR",
               "CORPS_SKILLS_DIR", "CORPS_KNOWLEDGE_DIR"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed or key.startswith("MCP_SERVER_")}
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")
    # -I ignores PYTHONUTF8 in this process. Match the UTF-8 tool children on Windows.
    return [str(python), "-I", "-X", "utf8", "-B", "-u", str(entry)], {
        "cwd": str(root), "env": env, "stderr": subprocess.DEVNULL,
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def encoded(payload):
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode() + b"\n"
    if len(raw) > LIMIT:
        raise ValueError("这次 Corps 请求超过本机输入上限，请缩小范围。")
    return raw


def decoded(raw):
    if not raw or len(raw) > LIMIT or not raw.endswith(b"\n"):
        raise ValueError("本机 Corps 未返回完整结果。请检查项目和 Python 依赖，未自动重试。")
    try:
        response = json.loads(raw)
    except (UnicodeError, ValueError):
        raise ValueError("本机 Corps 响应格式无效，已停止。") from None
    if not isinstance(response, dict) or response.get("type") == "error":
        raise ValueError("本机 Corps 未能完成本次请求。请核对版本、能力参数及原操作记录，未自动重试。")
    return response


def operation(op, *, expected=None, **fields):
    argv, options = launch(expected)
    try:
        result = subprocess.run(argv, input=encoded({"engine": ENGINE, "op": op, **fields}),
                                stdout=subprocess.PIPE, timeout=120, check=True, **options)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("本机 Corps 操作中断，请先核对结果。不会自动重试。") from None
    reply = decoded(result.stdout)
    if reply.get("type") != op:
        raise ValueError("本机 Corps 返回了不匹配的操作记录。")
    return reply


async def drive(context, row, complete, dispatch, check):
    """Relay only normalized turn metadata. The model and all effects stay gated by the host."""
    check()
    argv, options = launch(row.get("corpsLocation"))
    try:
        process = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, limit=LIMIT, **options)
    except OSError:
        raise ValueError("本机 Corps 无法启动，请检查 Python 环境。") from None

    async def write(data):
        process.stdin.write(encoded(data))
        await asyncio.wait_for(process.stdin.drain(), timeout=15)

    try:
        steps = context.get("steps", [])
        plan = next((step["action"]["steps"] for step in reversed(steps)
                     if step["action"].get("action") == "corps_plan"), [])
        outcomes = [step["action"]["action"] for step in steps
                    if step["action"].get("action") not in {"corps_plan", "read_run_source"}]
        if any(isinstance(step.get("result"), dict) and step["result"].get("completedSteps", 0) > 1 for step in steps):
            outcomes.append("workflow")
        # Reading the requested method prepares the plan. It is not task execution.
        started = any(step["action"]["action"] not in {"list_skills", "read_skill"} for step in steps)
        await write({"op": "run", "engine": ENGINE,
            "previousIds": [item["call_id"] for item in row["history"] if item.get("type") == "function_call"],
            "context": {"turns": 12 - row["modelCalls"], "hasSteps": started, "plan": plan, "outcomes": outcomes,
                        "goal": context["request"], "requestedSkill": context.get("requestedSkill"),
                        "startedAtMs": row.get("createdAt"),
                        "memories": context.get("relevantMemories", [])}})
        draft, pending = "", []
        while True:
            event = decoded(await asyncio.wait_for(process.stdout.readline(), timeout=45))
            check()
            if event["type"] == "model" and event.get("engine") == ENGINE and not pending:
                if event.get("phase") not in {"PLANNING", "EXECUTE", "VERIFY"} or type(event.get("tools")) is not bool:
                    raise ValueError("本机 Corps 返回未知的推理阶段。")
                draft, calls = await complete(event, draft)
                check()
                pending = [call["id"] for call in calls]
                await write({"text": draft, "finish": "tool_calls" if calls else "stop", "calls": calls})
            elif event["type"] == "dispatch" and pending and event.get("id") == pending[0]:
                result = dispatch(pending.pop(0))
                if not result["continue"]:
                    pending.clear()
                await write(result)
            elif event["type"] == "done" and not pending and isinstance(draft, str) and draft.strip():
                if await asyncio.wait_for(process.wait(), timeout=5) != 0:
                    raise ValueError("本机 Corps 未正常结束。")
                return draft
            else:
                raise ValueError("本机 Corps 回合与已验证的模型请求不一致，已停止。")
    except (TimeoutError, BrokenPipeError, ConnectionResetError):
        raise ValueError("本机 Corps 通信中断，已停止后续操作，未切换模型。") from None
    finally:
        process.stdin.close()
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
