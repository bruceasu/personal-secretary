from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import asyncio
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from secretary.models.corps import close_workers, project_root, single_model_request
from secretary.platform.client import LocalPlatform
from secretary.runtime import Runtime
from secretary.storage.sqlite import SQLiteStore


def inline_thread(*, target, **_kwargs):
    return SimpleNamespace(start=target)


class CorpsDirectModelTest(unittest.TestCase):
    def test_cancelling_a_command_stops_its_process_tree(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        started, survived = folder / "started", folder / "survived"
        self.enterContext(patch("secretary.models.corps._workers_stopping", False))
        self.addCleanup(close_workers)
        command = ("from pathlib import Path; import subprocess, sys, time; "
                   "subprocess.Popen([sys.executable, '-c', sys.argv[3], sys.argv[2]]); "
                   "Path(sys.argv[1]).touch(); time.sleep(20)")
        descendant = "from pathlib import Path; import sys, time; time.sleep(3); Path(sys.argv[1]).touch()"
        request = {"purpose": "text", "instruction": "Cancel this fixture", "config": {
            "provider": "command", "command": [sys.executable, "-c", command, str(started), str(survived), descendant],
            "cwd": str(folder)}}

        async def cancel():
            cancelled = threading.Event()
            running = asyncio.create_task(single_model_request(request, cancelled))
            try:
                for _ in range(100):
                    if started.exists() or running.done():
                        break
                    await asyncio.sleep(0.1)
                self.assertTrue(started.exists())
                cancelled.set()
                with self.assertRaisesRegex(RuntimeError, "ATTEMPT_CANCELLED"):
                    await running
                await asyncio.sleep(3.1)
                self.assertFalse(survived.exists())
            finally:
                if not running.done():
                    cancelled.set()
                    with self.assertRaises(RuntimeError):
                        await running

        asyncio.run(cancel())

    def test_configured_command_runs_in_corps_for_text_and_approved_turns(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = SQLiteStore(folder / "private", "command-owner", "command-agent")
        self.addCleanup(store.close)
        self.enterContext(patch("secretary.models.corps._workers_stopping", False))
        self.addCleanup(close_workers)
        self.enterContext(patch.dict(os.environ, {"CORPS_CONFIG_DIR": str(folder / "corps")}))
        script = (
            "import json, os, sys; "
            "text = sys.stdin.read(); "
            "assert os.getcwd() == sys.argv[1]; "
            "print('Fixture result' if 'Standalone check' in text or 'Fixture PC' in text "
            "else json.dumps({'action':'pc_status'}))"
        )
        runtime = Runtime(store, LocalPlatform(), [sys.executable, "-B", "-c", script, os.getcwd()])
        self.assertEqual(runtime.model("Standalone check"), "Fixture result")
        runtime.model = Mock(side_effect=AssertionError("The secretary must not execute model turns."))
        work = store.put("work", "work", {"title": "Fixture", "body": "", "state": "READY",
                         "conversationOnly": True, "assistantMode": "daily"}, 0)
        text = "Check my computer status."
        store.put("message", "msg", {"workId": "work", "state": "PENDING", "text": text, "createdAt": 1}, 0)
        with (
            patch("secretary.assistant.daily.threading", SimpleNamespace(Thread=inline_thread, Lock=threading.Lock)),
            patch("secretary.assistant.pc.pc_status", return_value={"system": "Fixture PC"}) as pc,
        ):
            runtime.daily.run(work, text, "msg")
            row = runtime.runs.records("SECRETARY_RUN")[0]
            self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
            pc.assert_not_called()
            confirmation = next(item for item in store.list("decision")
                                if item.get("kind") == "DAILY_CONFIRMATION" and item.get("state") == "WAITING")
            runtime.daily.confirm(confirmation["id"], confirmation["revision"], True)
            pc.assert_called_once()
        self.assertEqual(runtime.runs.records("SECRETARY_RUN")[0]["state"], "SUCCEEDED")
        runtime.model.assert_not_called()

    def test_responses_worker_resumes_with_the_approved_tool_receipt(self):
        self.assert_round_trip("responses")

    def test_chat_completions_worker_resumes_with_the_approved_tool_receipt(self):
        self.assert_round_trip("chat-completions")

    def assert_round_trip(self, protocol):
        if not (project_root() / "src" / "secretary_host" / "model.py").is_file():
            self.skipTest("The adjacent Corps checkout needs its embedded model adapter.")
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = SQLiteStore(folder / "private", "test-owner", "test-agent")
        self.addCleanup(store.close)
        self.enterContext(patch("secretary.models.corps._workers_stopping", False))
        self.addCleanup(close_workers)
        self.enterContext(patch.dict(os.environ, {"CORPS_CONFIG_DIR": str(folder / "corps")}))
        received = []
        catalog_requests = []

        class Provider(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                catalog_requests.append((self.path, self.headers.get("Authorization")))
                response = b'{"data":[{"id":"fixture"}]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                received.append((self.path, self.headers.get("Authorization"), body))
                if len(received) == 1:
                    output = [{"type": "function_call", "id": "fc_pc", "call_id": "call_pc",
                               "name": "pc_status", "arguments": "{}", "status": "completed"}]
                else:
                    output = [{"type": "message", "id": "msg_fixture", "role": "assistant", "status": "completed",
                               "content": [{"type": "output_text", "text": "The check is complete.", "annotations": []}]}]
                if protocol == "chat-completions":
                    if len(received) == 1:
                        reply = {"role": "assistant", "content": None, "tool_calls": [{"id": "call_pc",
                                 "type": "function", "function": {"name": "pc_status", "arguments": "{}"}}]}
                    else:
                        reply = {"role": "assistant", "content": "The check is complete."}
                    payload = {"id": "chat_fixture", "object": "chat.completion", "created": 1, "model": "fixture",
                               "choices": [{"index": 0, "message": reply,
                                   "finish_reason": "tool_calls" if reply.get("tool_calls") else "stop"}],
                               "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}}
                else:
                    payload = {"id": "resp_fixture", "status": "completed", "output": output,
                               "usage": {"input_tokens": 7, "output_tokens": 3, "total_tokens": 10}}
                response = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        serving = threading.Thread(target=server.serve_forever, daemon=True)
        serving.start()
        self.addCleanup(server.server_close)
        self.addCleanup(serving.join, 5)
        self.addCleanup(server.shutdown)
        runtime = Runtime(store, LocalPlatform(), ["unused"])
        provider_url = f"http://127.0.0.1:{server.server_port}/v1"
        connection = runtime.settings.connections.create_api_key("fixture-key", provider_url)
        runtime.settings.value.update(provider="openai-agents", model="fixture", authMode="api-key", apiProtocol=protocol,
                                      **runtime.settings.connections.binding(connection["id"], "api-key"))
        if protocol == "responses":
            from secretary.models.catalog import list_models
            models = list_models(runtime.settings, {"service": "responses", "connectionId": connection["id"]})
            self.assertEqual(models["models"], ["fixture"])
            self.assertEqual(catalog_requests, [("/v1/models", "Bearer fixture-key")])
        work = store.put("work", "work", {"title": "Fixture", "body": "", "state": "READY",
                         "conversationOnly": True, "assistantMode": "daily"}, 0)
        text = "Check my computer status."
        store.put("message", "msg", {"workId": "work", "state": "PENDING", "text": text, "createdAt": 1}, 0)
        fake_pc = {"system": "Fixture", "logicalCpuCount": 2, "observedAt": 1}
        with (
            patch("secretary.assistant.daily.threading", SimpleNamespace(Thread=inline_thread, Lock=threading.Lock)),
            patch("secretary.assistant.pc.pc_status", return_value=fake_pc) as pc,
        ):
            runtime.daily.run(work, text, "msg")
            row = runtime.runs.records("SECRETARY_RUN")[0]
            self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
            pc.assert_not_called()
            self.assertEqual(len(received), 1)
            confirmation = next(item for item in store.list("decision")
                                if item.get("kind") == "DAILY_CONFIRMATION" and item.get("state") == "WAITING")
            runtime.daily.confirm(confirmation["id"], confirmation["revision"], True)
            pc.assert_called_once()
        row = runtime.runs.records("SECRETARY_RUN")[0]
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        self.assertEqual(len(received), 2)
        expected_path = "/v1/responses" if protocol == "responses" else "/v1/chat/completions"
        self.assertEqual(received[0][:2], (expected_path, "Bearer fixture-key"))
        history = received[1][2]["input" if protocol == "responses" else "messages"]
        self.assertIn("call_pc", json.dumps(history))
        self.assertIn("Fixture", json.dumps(history))
        self.assertNotIn("fixture-key", json.dumps(runtime.runs.export_record(row["id"])))


if __name__ == "__main__":
    unittest.main()
