import asyncio
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest
from unittest.mock import patch

from secretary.models import corps


class CorpsWorkerTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        source = (root / corps.BRIDGE).parent
        source.mkdir(parents=True)
        (source / "__init__.py").touch()
        (source / "actions.py").write_text(
            "from types import SimpleNamespace\nmcp_manager = SimpleNamespace(server_params={})\n",
            encoding="utf-8")
        (source / "bridge.py").write_text(dedent(r"""
            import json
            import os
            import sys
            import time

            wire = sys.stdout.buffer

            def receive():
                return json.loads(sys.stdin.buffer.readline())

            def send(response):
                wire.write(json.dumps(response).encode() + b"\n")
                wire.flush()

            def exchange(response):
                send(response)
                return receive()

            def main():
                request = receive()
                op = request["op"]
                if request.get("broken"):
                    os._exit(2)
                if request.get("hang"):
                    send({"type": "waiting"})
                    time.sleep(60)
                if op == "run":
                    send({"type": "model", "engine": "corps-v1", "tools": True, "phase": "EXECUTE"})
                    assert receive()["text"] == request["context"]["goal"]
                    return {"type": "done"}
                return {"type": op, "pid": os.getpid()}

            if __name__ == "__main__":
                send(main())
            """), encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {"AIW_CORPS_HOME": str(root),
                                                 "AIW_CORPS_PYTHON": sys.executable}))
        self.enterContext(patch.object(corps, "_workers_stopping", False))
        self.addCleanup(corps.close_workers)

    def run_conversation(self, prompt, complete=None):
        async def answer(_event, _draft):
            return prompt, []

        return asyncio.run(corps.drive({"request": prompt}, {"history": [], "modelCalls": 0},
                                      complete or answer, None, lambda: None))

    def test_reuses_one_worker_across_operations_and_event_loops(self):
        original = corps.operation("catalog")["pid"]
        self.assertEqual(self.run_conversation("first"), "first")
        self.assertEqual(self.run_conversation("second"), "second")
        self.assertEqual(corps.operation("preview")["pid"], original)
        self.assertNotEqual(corps.operation("execute")["pid"], original)

    def test_interrupted_conversation_discards_its_worker(self):
        original = corps.operation("catalog")["pid"]

        async def cancelled(_event, _draft):
            raise asyncio.CancelledError

        with self.assertRaises(asyncio.CancelledError):
            self.run_conversation("cancel", cancelled)
        self.assertNotEqual(corps.operation("catalog")["pid"], original)

    def test_catalog_can_run_while_a_conversation_holds_a_worker(self):
        original = corps.operation("catalog")["pid"]

        async def answer(_event, _draft):
            self.assertNotEqual(corps.operation("catalog")["pid"], original)
            return "nested catalog", []

        self.assertEqual(self.run_conversation("nested catalog", answer), "nested catalog")
        self.assertEqual(corps.operation("catalog")["pid"], original)

    def test_worker_exit_fails_request_and_new_request_can_start(self):
        original = corps.operation("catalog")["pid"]
        with self.assertRaises(ValueError):
            corps.operation("catalog", broken=True)
        self.assertNotEqual(corps.operation("catalog")["pid"], original)

    def test_shutdown_releases_a_blocked_pipe(self):
        with self.assertRaises(ValueError):
            with corps.worker_lease(*corps.launch()) as worker:
                request = corps.encoded({"op": "catalog", "hang": True})
                self.assertEqual(worker.submit(worker.exchange, request).result(timeout=5), {"type": "waiting"})
                pending = worker.submit(worker.read)
                corps.close_workers()
                pending.result(timeout=5)
        self.assertIsNotNone(worker.process.poll())
        self.assertFalse(worker.thread.is_alive())


if __name__ == "__main__":
    unittest.main()
