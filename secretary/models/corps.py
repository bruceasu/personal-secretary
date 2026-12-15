"""Transport to the user's local Corps checkout. No private Python path changes."""
import asyncio
import atexit
from concurrent.futures import Future
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
from queue import SimpleQueue
import signal
import subprocess
import sys
import threading


ENGINE = "corps-v1"
LIMIT = 2 * 1024 * 1024
BRIDGE = Path("src") / "secretary_host" / "bridge.py"


def project_root():
    configured = os.environ.get("AIW_CORPS_HOME", "").strip()
    if configured:
        root = Path(configured)
        if not root.is_absolute() or not (root / BRIDGE).is_file():
            raise ValueError("AIW_CORPS_HOME 须指定包含 src/secretary_host/bridge.py 的项目绝对路径。未改用其他目录。")
        return root.resolve()
    # A frozen service's __file__ points inside its bundle, not at the application folder.
    secretary = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
                 else Path(__file__).resolve().parents[2])
    aiw_de = secretary.parent
    for root in (aiw_de.parent / "corps", secretary.parent / "corps"):
        if (root / BRIDGE).is_file():
            return root.resolve()
    raise ValueError("在 aiw-de 和个人秘书的同级目录均未找到 corps/src/secretary_host/bridge.py。请设置 AIW_CORPS_HOME。")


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
    from secretary.assistant.applications import APPLICATION_TOOLS, APPLICATION_TOOLS_DIR

    root, python, _ = location(expected)
    entry = root / BRIDGE
    # Do not pass the secretary's model keys, platform credentials, PYTHONPATH or startup hooks.
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "HOME", "USERPROFILE",
               "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES",
               "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "CORPS_CONFIG_DIR", "CORPS_TOOLS_DIR",
               "CORPS_SKILLS_DIR", "CORPS_KNOWLEDGE_DIR", "AIW_CODEX_PATH", "CODEX_HOME"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed or key.startswith("MCP_SERVER_")}
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")
    env["CORPS_APPLICATION_TOOLS_DIR"] = str(APPLICATION_TOOLS_DIR)
    env["SECRETARY_APPLICATION_TOOLS"] = ",".join(APPLICATION_TOOLS)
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


class Worker:
    def __init__(self, argv, options):
        self.key = (argv, options)
        entry = Path(__file__).with_name("corps_worker_entry.py")
        command = [*argv[:-1], str(entry), argv[-1]]
        self.job = None
        if os.name == "nt":
            from secretary.models.windows_process import WindowsJob
            # The venv launcher can start another Python process. The Job owns
            # both so abandoning a blocked exchange also releases its pipes.
            bootstrap = sys._base_executable
            if getattr(sys, "frozen", False):
                probe = [*argv[:-1], "-c", "import sys; print(sys._base_executable)"]
                bootstrap = subprocess.check_output(probe, timeout=5, **options).decode("utf-8").strip()
            self.job = WindowsJob()
            try:
                self.process = self.job.start(command, options["cwd"], options["env"], bootstrap_python=bootstrap)
            except BaseException:
                self.job.close()
                raise
        else:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            start_new_session=True, **options)
        self.close_lock = threading.Lock()
        self.jobs = SimpleQueue()
        self.thread = threading.Thread(target=self._serve_io, name="corps-stdio", daemon=True)
        self.thread.start()

    def _serve_io(self):
        while (job := self.jobs.get()) is not None:
            future, call, args = job
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(call(*args))
                except Exception as error:
                    future.set_exception(error)

    def submit(self, call, *args):
        with self.close_lock:
            if self.process.stdin.closed:
                raise BrokenPipeError("Corps worker is closed.")
            future = Future()
            self.jobs.put((future, call, args))
            return future

    def write(self, raw):
        self.process.stdin.write(raw)
        self.process.stdin.flush()

    def read(self):
        return decoded(self.process.stdout.readline(LIMIT + 1))

    def exchange(self, raw):
        self.write(raw)
        return self.read()

    def close(self):
        with self.close_lock:
            if self.process.stdin.closed:
                return
            if self.job:
                self.job.close()
            else:
                # Give the worker a chance to terminate Codex's separate
                # process group before releasing the embedded worker group.
                if self.process.poll() is None:
                    try:
                        self.process.terminate()
                        self.process.wait(timeout=3)
                    except (ProcessLookupError, subprocess.TimeoutExpired):
                        pass
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.process.wait()
            self.jobs.put(None)
            self.thread.join()
            self.process.stdin.close()
            self.process.stdout.close()


_worker_lock = threading.Lock()
_idle_workers = []
_active_workers = set()
_control_worker = None
_control_lock = threading.Lock()
_workers_stopping = False


@contextmanager
def worker_lease(argv, options):
    with _worker_lock:
        if _workers_stopping:
            raise BrokenPipeError("Corps workers are shutting down.")
        stale = [worker for worker in _idle_workers
                 if worker.key != (argv, options) or worker.process.poll() is not None]
        for worker in stale:
            _idle_workers.remove(worker)
            worker.close()
        try:
            worker = _idle_workers.pop() if _idle_workers else Worker(argv, options)
        except (RuntimeError, subprocess.SubprocessError) as error:
            raise OSError("Corps worker could not start.") from error
        _active_workers.add(worker)
    reusable = False
    try:
        yield worker
        reusable = True
    finally:
        with _worker_lock:
            active = worker in _active_workers
            _active_workers.discard(worker)
            if reusable and active and len(_idle_workers) < 2 and worker.process.poll() is None:
                _idle_workers.append(worker)
            else:
                worker.close()


def warm_worker():
    global _workers_stopping
    with _worker_lock:
        _workers_stopping = False
    try:
        with worker_lease(*launch()):
            pass
    except (OSError, ValueError):
        # Corps may be configured later. Report startup errors on the actual request.
        pass


def close_workers():
    global _control_worker, _workers_stopping
    with _worker_lock:
        _workers_stopping = True
        workers = [*_idle_workers, *_active_workers]
        if _control_worker is not None:
            workers.append(_control_worker)
            _control_worker = None
        _idle_workers.clear()
        _active_workers.clear()
        for worker in workers:
            worker.close()


atexit.register(close_workers)


def model_control(directory, method, *args):
    """Keep the OAuth browser callback alive between settings requests."""
    global _control_worker
    argv, options = launch()
    with _control_lock:
        with _worker_lock:
            if _workers_stopping:
                raise ValueError("本机 Corps 正在关闭。")
            worker = _control_worker
            if (worker is None or worker.key != (argv, options) or worker.directory != directory
                    or worker.process.poll() is not None):
                if worker is not None:
                    worker.close()
                    _control_worker = None
                try:
                    worker = _control_worker = Worker(argv, options)
                    worker.directory = directory
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    raise ValueError("本机 Corps 模型连接服务无法启动。") from None
        try:
            raw = encoded({"op": "model-control", "directory": str(directory), "method": method, "args": args})
            response = worker.submit(worker.exchange, raw).result(timeout=30)
            checked_operation("model-control", response)
        except (TimeoutError, OSError, ValueError):
            with _worker_lock:
                if _control_worker is worker:
                    _control_worker = None
                    worker.close()
            raise ValueError("本机 Corps 模型连接操作中断，请检查 Corps 版本。") from None
        return model_result(response, "result")


def cancel_model_login(directory):
    global _control_worker
    with _worker_lock:
        worker = _control_worker
        if worker is None or worker.directory != directory or _workers_stopping:
            return {"note": "没有进行中的 ChatGPT 登录。"}
    try:
        return model_control(directory, "cancel_login")
    except (OSError, ValueError):
        with _worker_lock:
            if _control_worker is worker:
                _control_worker = None
                worker.close()
        return {"note": "原 ChatGPT 登录进程已关闭，可以重新发起登录。"}


def model_result(response, *fields):
    from secretary.models.credentials import ModelAuthRequired

    if response.get("authRequired"):
        raise ModelAuthRequired(response["authRequired"])
    if response.get("errorCode"):
        raise RuntimeError(response["errorCode"])
    if response.get("failed"):
        message = response["failed"]
        raise ValueError(message if isinstance(message, str) else "Corps 模型请求未完成，没有执行工具。")
    field = next((field for field in fields if field in response), None)
    if field is None:
        raise ValueError("Corps 返回了不完整的模型结果。")
    return response[field]


async def single_model_request(request, cancelled=None):
    if cancelled is not None and cancelled.is_set():
        raise RuntimeError("ATTEMPT_CANCELLED")
    argv, options = launch()
    with worker_lease(argv, options) as worker:
        if cancelled is not None and cancelled.is_set():
            raise RuntimeError("ATTEMPT_CANCELLED")
        future = worker.submit(worker.exchange, encoded({"op": "model-request", "request": request}))
        pending = asyncio.wrap_future(future)
        deadline = asyncio.get_running_loop().time() + 125
        try:
            while not pending.done():
                if (cancelled is not None and cancelled.is_set()) or asyncio.get_running_loop().time() >= deadline:
                    raise RuntimeError("ATTEMPT_CANCELLED")
                await asyncio.wait({pending}, timeout=0.1)
            if cancelled is not None and cancelled.is_set():
                raise RuntimeError("ATTEMPT_CANCELLED")
            response = pending.result()
            checked_operation("provider-result", response)
            model_result(response, "output", "text")
            return response
        finally:
            if not pending.done():
                pending.cancel()


def operation(op, *, expected=None, **fields):
    argv, options = launch(expected)
    raw = encoded({"engine": ENGINE, "op": op, **fields})
    try:
        if op in {"catalog", "preview", "read-content"}:
            with worker_lease(argv, options) as worker:
                reply = worker.submit(worker.exchange, raw).result(timeout=120)
                return checked_operation(op, reply)
        result = subprocess.run(argv, input=raw, stdout=subprocess.PIPE, timeout=120, check=True, **options)
    except (OSError, subprocess.SubprocessError, TimeoutError):
        raise ValueError("本机 Corps 操作中断，请先核对结果。不会自动重试。") from None
    return checked_operation(op, decoded(result.stdout))


def checked_operation(op, reply):
    if reply.get("type") != op:
        raise ValueError("本机 Corps 返回了不匹配的操作记录。")
    return reply


def read_content(kind, *, expected=None, **fields):
    response = operation("read-content", expected=expected, kind=kind, **fields)
    if response.get("rejected"):
        raise ValueError(response["rejected"])
    return response["output"]


async def drive(context, row, complete, dispatch, check, *, direct_model=False):
    """Drive the embedded Corps loop while enforcing the secretary's tool boundary."""
    check()
    argv, options = launch(row.get("corpsLocation"))
    try:
        with worker_lease(argv, options) as worker:
            return await drive_worker(worker, context, row, complete, dispatch, check, direct_model)
    except (TimeoutError, OSError):
        raise ValueError("本机 Corps 通信中断，已停止后续操作，未切换模型。") from None


async def provider_request(worker, request, check):
    future = worker.submit(worker.write, encoded({"providerRequest": request}))
    await asyncio.wait_for(asyncio.wrap_future(future), timeout=15)
    pending = asyncio.wrap_future(worker.submit(worker.read))
    deadline = asyncio.get_running_loop().time() + 125
    try:
        while not pending.done():
            check()
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError
            await asyncio.wait({pending}, timeout=0.25)
        check()
        response = pending.result()
    finally:
        if not pending.done():
            pending.cancel()
    checked_operation("provider-result", response)
    model_result(response, "output", "text")
    return response


async def drive_worker(worker, context, row, complete, dispatch, check, direct_model):
    async def write(data):
        future = worker.submit(worker.write, encoded(data))
        await asyncio.wait_for(asyncio.wrap_future(future), timeout=15)

    async def provider(request, event):
        if event.get("directModel") is not True:
            raise ValueError("本机 Corps 版本不支持直接请求模型，请更新所选 Corps。")
        return await provider_request(worker, request, check)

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
        future = worker.submit(worker.read)
        event = await asyncio.wait_for(asyncio.wrap_future(future), timeout=45)
        check()
        if event["type"] == "model" and event.get("engine") == ENGINE and not pending:
            if event.get("phase") not in {"PLANNING", "EXECUTE", "VERIFY"} or type(event.get("tools")) is not bool:
                raise ValueError("本机 Corps 返回未知的推理阶段。")
            if direct_model:
                async def request_model(request):
                    return await provider(request, event)
                draft, calls = await complete(event, draft, request_model)
            else:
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
            return draft
        else:
            raise ValueError("本机 Corps 回合与已验证的模型请求不一致，已停止。")
