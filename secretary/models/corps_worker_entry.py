"""Run the selected Corps bridge repeatedly in a dedicated Python interpreter."""
import asyncio
import os
from pathlib import Path
import signal
import sys


def main():
    package = Path(sys.argv[1]).resolve().parent
    sys.path.insert(0, str(package.parent))
    wire = sys.stdout.buffer
    sys.stdout = sys.stderr

    from secretary_host import bridge
    from secretary_host.actions import mcp_manager

    bridge.wire = wire
    mcp_environment = {key: value for key, value in os.environ.items() if key.startswith("MCP_SERVER_")}
    receive = bridge.receive
    connections = None

    def stop(_signal, _frame):
        active = sys.modules.get("_runtime.clients.text_process") or sys.modules.get("secretary_text_model")
        if active is not None:
            active.SHUTDOWN.set()
        raise KeyboardInterrupt

    if os.name != "nt":
        signal.signal(signal.SIGTERM, stop)

    def ready():
        return (package / "model.py").is_file() and (package / "connections.py").is_file()

    def connection_operation(request):
        nonlocal connections
        from secretary_host.connections import ModelAuthRequired, ModelConnections

        directory = Path(request["directory"])
        if connections is None:
            connections = ModelConnections(directory)
        if directory != connections.directory:
            raise ValueError("Model store changed during a control session.")
        name = request["method"]
        if name not in {"public", "create_api_key", "binding", "catalog", "disconnect",
                       "begin_login", "cancel_login", "import_metadata"}:
            raise ValueError("Unsupported model connection operation.")
        try:
            return {"type": "model-control", "result": getattr(connections, name)(*request["args"])}
        except ModelAuthRequired as error:
            return {"type": "model-control", "authRequired": str(error)}
        except ValueError as error:
            return {"type": "model-control", "failed": str(error)}

    def next_request():
        if not sys.stdin.buffer.peek(1):
            raise EOFError
        request = receive()
        if request.get("op") not in {"run", "catalog", "preview", "read-content", "model-control", "model-request"}:
            raise ValueError("Invalid worker operation.")
        return request

    while True:
        try:
            request = next_request()
        except EOFError:
            return
        except Exception as error:
            bridge.send({"type": "error", "error": type(error).__name__})
            return

        try:
            if request["op"] == "model-control":
                if not ready():
                    bridge.send({"type": "model-control", "failed": "本机 Corps 版本没有模型连接模块，请更新对应的 Corps。"})
                    continue
                bridge.send(connection_operation(request))
                continue
            if request["op"] == "model-request":
                if not ready():
                    bridge.send({"type": "provider-result", "failed": "本机 Corps 版本没有模型连接模块，请更新对应的 Corps。"})
                    continue
                from secretary_host.model import model_response
                bridge.send(asyncio.run(model_response(request["request"])))
                continue
            # Discovery consumes these variables and mutates the registry.
            os.environ.update(mcp_environment)
            mcp_manager.server_params.clear()

            def receive_request():
                bridge.receive = receive
                return request

            bridge.receive = receive_request
            bridge.send(bridge.main())
        except Exception as error:
            bridge.send({"type": "error", "error": type(error).__name__})
            return


if __name__ == "__main__":
    main()
