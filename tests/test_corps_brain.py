"""Offline Corps integration. No account, real PC readings or existing private store."""

import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from secretary.assistant.runs import body
from secretary.assistant.skills import PersonalSkills
from secretary.models import corps
from secretary.models.corps import ENGINE
from secretary.platform.authorization import AuthorizationRequired
from secretary.platform.client import LocalPlatform
from secretary.runtime import Runtime
from secretary.storage.sqlite import SQLiteStore


BRIEF_CASE = PROJECT_ROOT / "examples" / "ai-agent-brief" / "case.md"


def completed(*items, status="completed"):
    return SimpleNamespace(id="fixture", output=list(items), status=status,
                           usage=SimpleNamespace(input_tokens=5, output_tokens=3))


def tool(tool_name, call_id="first", **arguments):
    return {"type": "function_call", "status": "completed", "call_id": call_id,
            "name": tool_name, "arguments": json.dumps(arguments)}


def message(text="完成"):
    return {"id": "msg_fixture", "type": "message", "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": text, "annotations": []}]}


def inline_thread(*, target, **_kwargs):
    return SimpleNamespace(start=target)


class CorpsLocationTest(unittest.TestCase):
    """Check the launcher without running any of the placeholder files."""

    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "任意 安裝位置"
        self.secretary = self.base / "aiw-de" / "personal-secretary"
        self.outer = self.base / "corps"
        self.inner = self.secretary.parent / "corps"
        self.enterContext(patch.dict(os.environ, {"AIW_CORPS_HOME": "", "AIW_CORPS_PYTHON": ""}))
        self.enterContext(patch.object(sys, "frozen", False, create=True))
        self.enterContext(patch.object(corps, "__file__", str(self.secretary / "secretary" / "models" / "corps.py")))

    @staticmethod
    def checkout(folder):
        entry = folder / "src" / "secretary_host" / "bridge.py"
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.touch()
        return folder

    def assert_selected(self, root, interpreter=None):
        argv, options = corps.launch()
        self.assertEqual(Path(argv[-1]), root / "src" / "secretary_host" / "bridge.py")
        self.assertEqual(Path(options["cwd"]), root)
        self.assertEqual(Path(argv[0]), Path(interpreter or sys.executable))

    def test_explicit_location_takes_priority_even_when_both_neighbors_exist(self):
        self.checkout(self.outer)
        self.checkout(self.inner)
        configured = self.checkout(self.base / "其他位置" / "custom-name")
        os.environ["AIW_CORPS_HOME"] = str(configured)
        self.assert_selected(configured)

    def test_aiw_neighbor_precedes_secretary_neighbor(self):
        self.checkout(self.inner)
        self.checkout(self.outer)
        self.assert_selected(self.outer)

    def test_secretary_neighbor_is_used_if_outer_entry_is_missing(self):
        self.outer.mkdir(parents=True)
        self.checkout(self.inner)
        self.assert_selected(self.inner)

    def test_no_entry_and_invalid_explicit_locations_fail_without_guessing(self):
        with self.assertRaisesRegex(ValueError, "AIW_CORPS_HOME"):
            corps.launch()
        self.checkout(self.outer)
        self.checkout(self.inner)
        for wrong in ("relative", str(self.base / "missing")):
            with self.subTest(wrong=wrong), patch.dict(os.environ, {"AIW_CORPS_HOME": wrong}):
                with self.assertRaisesRegex(ValueError, "AIW_CORPS_HOME"):
                    corps.launch()
        os.environ["AIW_CORPS_PYTHON"] = "relative"
        with self.assertRaisesRegex(ValueError, "AIW_CORPS_PYTHON"):
            corps.launch()

    def test_packaged_service_uses_application_location_and_never_calls_itself_as_python(self):
        self.checkout(self.outer)
        app = self.base / "portable" / "suite" / "Secretary" / "secretary.exe"
        app.parent.mkdir(parents=True)
        app.touch()
        selected = self.checkout(app.parent.parent / "corps")
        interpreter = Path(sys.executable)
        with patch.object(sys, "frozen", True), patch.object(sys, "executable", str(app)):
            with self.assertRaisesRegex(ValueError, "AIW_CORPS_PYTHON"):
                corps.launch()
            venv = selected / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            venv.parent.mkdir(parents=True)
            venv.touch()
            self.assert_selected(selected, venv)
            os.environ["AIW_CORPS_PYTHON"] = str(app)
            with self.assertRaisesRegex(ValueError, "AIW_CORPS_PYTHON"):
                corps.launch()
            os.environ["AIW_CORPS_PYTHON"] = str(interpreter)
            self.assert_selected(selected, interpreter)

    def test_new_higher_priority_checkout_cannot_take_over_an_active_run(self):
        self.checkout(self.inner)
        identity = corps.location()[2]
        self.checkout(self.outer)
        with patch.object(corps.subprocess, "run") as spawn:
            with self.assertRaisesRegex(ValueError, "Corps 项目或解释器已变化"):
                corps.operation("catalog", expected=identity)
            spawn.assert_not_called()
        self.assert_selected(self.outer)


class SecretaryBrainTest(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.directory = Path(root)
        self.enterContext(patch.dict(os.environ, {"CORPS_CONFIG_DIR": str(self.directory / "corps"),
            "CORPS_KNOWLEDGE_DIR": str(self.directory / "corps" / "memory"),
            "CORPS_TOOLS_DIR": str(self.directory / "corps" / "tools"),
            "CORPS_SKILLS_DIR": str(self.directory / "corps" / "skills")}))
        for key in list(os.environ):
            if key.startswith("MCP_SERVER_"):
                del os.environ[key]
        self.store = SQLiteStore(self.directory / "private", "test-owner", "test-agent")
        self.addCleanup(self.store.close)
        self.runtime = Runtime(self.store, LocalPlatform(), ["unused"])
        self.work = self.store.put("work", "work", {"title": "Fixture", "body": "", "state": "READY",
            "conversationOnly": True, "assistantMode": "daily"}, 0)
        self.runtime.model = Mock(side_effect=AssertionError("unplanned command model"))
        async def text_provider(_worker, request, _check):
            images = request.get("images")
            text = self.runtime.model(request["instruction"], images=images) if images else self.runtime.model(request["instruction"])
            return {"text": text, "usage": {}}
        self.enterContext(patch("secretary.models.corps.provider_request", side_effect=text_provider))
        self.enterContext(patch("secretary.assistant.daily.threading", SimpleNamespace(Thread=inline_thread, Lock=threading.Lock)))
        self.skills = self.enterContext(patch("secretary.assistant.daily.PersonalSkills")).return_value
        self.skills.requested_name.side_effect = PersonalSkills().requested_name
        self.skills.perform.return_value = {"skills": ["mock"]}
        self.pc = self.enterContext(patch("secretary.assistant.pc.pc_status", return_value={
            "system": "Fixture OS", "logicalCpuCount": 4, "observedAt": 1000,
            "memory": {"availableBytes": 2048}, "systemDisk": {"freeBytes": 1024}}))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("must stay offline")))

    def api(self, *replies, protocol="responses"):
        self.runtime.settings.value.update(provider="openai-agents", model="fixture", authMode="api-key",
            key="fixture-key", endpoint="https://model.invalid/v1", apiProtocol=protocol)
        create = AsyncMock(side_effect=replies)

        async def provider(_worker, request, check):
            check()
            tools = [{"name": name, "parameters": schema} for name, schema in request["schemas"].items()]
            if protocol == "chat-completions":
                messages = [{"tool_call_id": row["call_id"], "content": row["output"]}
                            if row.get("type") == "function_call_output" else row for row in request["history"]]
                result = await create(messages=messages, tools=tools)
                reply = result.choices[0].message
                output = [tool(item.function.name, item.id, **json.loads(item.function.arguments))
                          for item in (reply.tool_calls or [])]
                if reply.content:
                    output.append(message(reply.content))
                return {"output": output, "usage": {}}
            result = await create(input=request["history"], instructions=request["instruction"], tools=tools, store=False)
            if result.status != "completed":
                raise ValueError("Incomplete model response")
            return {"output": result.output, "usage": vars(result.usage)}

        self.enterContext(patch("secretary.models.corps.provider_request", side_effect=provider))
        return create

    def request(self, text="整理這項工作"):
        self.store.put("message", "msg", {"workId": "work", "state": "PENDING", "text": text, "createdAt": 1}, 0)
        self.runtime.daily.run(self.work, text, "msg")
        return self.current()

    def current(self):
        records = self.runtime.runs.records("SECRETARY_RUN")
        self.assertEqual(len(records), 1, self.store.get("message", "msg"))
        return records[0]

    def confirmation(self):
        return next(row for row in self.store.list("decision")
                    if row.get("kind") == "DAILY_CONFIRMATION" and row.get("state") == "WAITING")

    def answer(self, accepted):
        row = self.confirmation()
        return self.runtime.daily.confirm(row["id"], row["revision"], accepted)

    def receipts(self):
        return self.runtime.runs.records("SECRETARY_TOOL", self.current()["id"])

    def outputs(self):
        return {item["call_id"]: json.loads(item["output"]) for item in self.current()["history"]
                if item.get("type") == "function_call_output"}

    def test_api_uses_corps_with_real_journal_and_bound_tool_results(self):
        create = self.api(completed(tool("list_skills")), completed(message()))
        self.assertEqual(self.runtime.settings.public()["engine"], ENGINE)
        row = self.request()
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        phases = [item["state"] for item in self.runtime.runs.records("SECRETARY_EVENT", row["id"])
                  if item.get("type") == "corps-phase"]
        self.assertEqual(phases, ["PLANNING", "EXECUTE"])
        self.assertEqual(row["engine"], "corps-v1")
        self.assertEqual((row["modelCalls"], row["toolCalls"]), (2, 1))
        self.assertEqual(self.outputs(), {"first": {"skills": ["mock"]}})
        self.assertEqual(create.await_args.kwargs["input"][-1]["call_id"], "first")
        self.assertFalse(create.await_args.kwargs["store"])
        public = self.runtime.runs.for_message("msg")["runs"][0]
        self.assertEqual((public["engine"], public["inputTokens"], public["outputTokens"]), (ENGINE, 10, 6))
        self.assertNotIn("history", public)
        exported = self.runtime.runs.export_record(row["id"])
        self.assertEqual(exported["engine"], ENGINE)
        self.assertEqual(exported["tools"][0]["callId"], "first")
        self.assertNotIn("fixture-key", json.dumps(exported))

    def test_command_and_codex_keep_their_selected_connection_and_private_context(self):
        self.store.put("memory", "local", {"text": "Fixture available"}, 0)
        self.store.put("memory", "other", {"text": "Fixture outside", "sourceOnly": True, "sourceWorkId": "else"}, 0)
        self.runtime.settings.value.update(provider="codex-app-server")
        self.runtime.model.side_effect = ['{"action":"list_skills"}', "結果已整理"]
        row = self.request()
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        self.assertEqual(row["binding"]["provider"], "codex-app-server")
        prompt = self.runtime.model.call_args.args[0]
        self.assertIn("Fixture available", prompt)
        self.assertNotIn("Fixture outside", prompt)
        self.assertIn("mock", prompt)
        self.assertFalse(self.runtime.runs.public()[0]["usageKnown"])
        self.assertEqual(len(self.outputs()), 1)

    def test_pc_approval_resumes_after_restart_and_does_not_dispatch_siblings(self):
        self.api(completed(tool("pc_status"), tool("list_skills", "second")), completed(message()))
        row = self.request("請檢查我的電腦")
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        self.pc.assert_not_called()
        self.skills.perform.assert_not_called()
        self.assertEqual(self.outputs()["first"]["status"], "WAITING_USER")
        self.assertEqual(self.outputs()["second"]["status"], "NOT_EXECUTED")
        original = self.confirmation()
        self.assertEqual(original["action"], {"action": "pc_status"})
        self.assertEqual(original["receiptKey"], self.receipts()[0]["id"])
        settings = self.runtime.settings.value.copy()
        self.runtime = Runtime(self.store, LocalPlatform(), ["unused"])
        self.runtime.settings.value.update(settings)
        self.answer(True)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        self.assertEqual(self.current()["id"], row["id"])
        self.pc.assert_called_once_with()
        self.skills.perform.assert_not_called()
        self.assertEqual(self.outputs()["first"]["logicalCpuCount"], 4)
        self.assertEqual(self.receipts()[0]["state"], "SUCCEEDED")
        with self.assertRaises(ValueError):
            self.runtime.daily.confirm(original["id"], original["revision"], True)
        self.pc.assert_called_once()

    def test_rejected_command_request_cancels_receipt_and_never_reads_pc(self):
        self.runtime.model.side_effect = ['{"action":"pc_status"}']
        self.request("睇吓我部 PC")
        self.assertEqual(self.answer(False)["state"], "REJECTED")
        self.assertEqual(self.current()["state"], "CANCELLED")
        self.assertEqual(self.receipts()[0]["state"], "NOT_EXECUTED")
        self.assertEqual(next(iter(self.outputs().values()))["status"], "NOT_EXECUTED")
        self.runtime.model.assert_called_once()
        self.pc.assert_not_called()

    def test_invalid_batch_never_starts_a_valid_first_tool(self):
        self.api(completed(tool("list_skills"), tool("pc_status", "second", path="untrusted")))
        self.assertEqual(self.request()["state"], "FAILED")
        self.assertFalse(self.receipts())
        self.skills.perform.assert_not_called()
        self.pc.assert_not_called()

    def test_incomplete_response_cannot_trigger_a_confirmation(self):
        self.api(completed(tool("pc_status"), status="incomplete"))
        self.assertEqual(self.request()["state"], "FAILED")
        self.assertFalse(self.receipts())
        self.pc.assert_not_called()
        self.runtime.model.assert_not_called()

    def test_duplicate_call_id_rejected_across_turns(self):
        self.api(completed(tool("list_skills")), completed(tool("pc_status")))
        self.assertEqual(self.request()["state"], "FAILED")
        self.assertEqual(len(self.receipts()), 1)
        self.pc.assert_not_called()

    def test_api_final_text_is_never_dispatched_as_a_tool(self):
        self.api(completed(message('{"action":"pc_status"}')))
        self.assertEqual(self.request()["state"], "FAILED")
        self.assertFalse(self.receipts())
        self.pc.assert_not_called()

    def test_file_write_uses_existing_approval_and_effect_deduplication(self):
        target = self.directory / "report.txt"
        action = {"action": "create_file", "path": str(target), "text": "fixture"}
        self.runtime.model.side_effect = [json.dumps(action), json.dumps(action), "已完成"]
        self.assertEqual(self.request("请创建文件并保存报告")["state"], "WAITING_USER")
        self.assertFalse(target.exists())
        self.answer(True)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        self.assertEqual(target.read_text(encoding="utf-8"), "fixture")
        self.assertEqual(len(self.receipts()), 1)
        self.assertEqual(self.current()["toolCalls"], 1)
        self.assertEqual(self.current()["modelCalls"], 3)
        self.assertEqual(len(self.outputs()), 2)
        self.assertEqual({out["status"] for out in self.outputs().values()}, {"CREATED"})

    def test_changed_connection_stops_before_admitting_an_approved_action(self):
        self.runtime.model.side_effect = ['{"action":"pc_status"}']
        self.request()
        self.runtime.settings.value["model"] = "other-account"
        with self.assertRaises(ValueError):
            self.answer(True)
        self.pc.assert_not_called()
        self.assertEqual(self.confirmation()["state"], "WAITING")
        self.assertEqual(self.receipts()[0]["state"], "WAITING")

    def test_approved_file_source_remains_available_after_projection(self):
        path = self.directory / "source.txt"
        path.write_text("x" * 9000 + "tail", encoding="utf-8")
        create = self.api(completed(tool("read_file", path=str(path))))
        row = self.request("請閱讀文件")
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        source = row["id"] + ":source:first"
        self.assertIsNone(self.store.get("runtime", source))
        create.side_effect = [completed(tool("read_run_source", "read-tail", sourceId=source, offset=8000)),
                              completed(message("讀到文件結尾"))]
        self.answer(True)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        self.assertIn("tail", self.outputs()["read-tail"]["text"])
        projected = next(item for item in create.await_args.kwargs["input"]
                         if item.get("type") == "function_call_output" and item.get("call_id") == "first")
        self.assertEqual(json.loads(projected["output"])["sourceId"], source)
        self.assertTrue(self.outputs()["first"]["text"].endswith("tail"))

    def test_approved_file_search_projects_a_tool_receipt(self):
        folder = self.directory / "reports"
        folder.mkdir()
        (folder / "report.txt").write_text("first line\nexact match", encoding="utf-8")
        create = self.api(completed(tool("search_files", path=str(folder), query="exact")))
        row = self.request("請在報告目錄搜尋文字")
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        self.assertEqual(self.outputs()["first"]["status"], "WAITING_USER")
        create.side_effect = [completed(message("找到一處"))]
        self.answer(True)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        matches = [{"path": "report.txt", "line": 2, "text": "exact match"}]
        self.assertEqual(self.outputs()["first"]["matches"], matches)
        projected = next(item for item in create.await_args.kwargs["input"]
                         if item.get("type") == "function_call_output" and item.get("call_id") == "first")
        self.assertEqual(json.loads(projected["output"])["matches"], matches)

    def test_changed_receipt_cannot_authorize_a_read(self):
        self.runtime.model.side_effect = ['{"action":"pc_status"}']
        self.request()
        pending = self.confirmation()
        self.runtime.runs.save(pending, receiptKey="unrelated")
        with self.assertRaises(ValueError):
            self.answer(True)
        self.assertEqual(self.current()["state"], "WAITING_USER")
        self.pc.assert_not_called()

    def test_pause_and_resume_discard_inflight_model_action_and_keep_budget(self):
        def pause(_prompt):
            row = self.current()
            self.runtime.runs.control({"control": "pause", "requestId": "pause-1",
                                       "runId": row["id"], "revision": row["revision"]})
            return '{"action":"pc_status"}'
        self.runtime.model.side_effect = pause
        row = self.request()
        self.assertEqual(row["state"], "PAUSED", row.get("note"))
        self.runtime.model.side_effect = ["已繼續"]
        self.runtime.runs.control({"control": "resume", "requestId": "resume-1",
                                   "runId": row["id"], "revision": row["revision"]})
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        self.assertEqual(self.current()["modelCalls"], 2)
        self.assertFalse(self.receipts())
        self.pc.assert_not_called()

    def test_platform_authorization_preserves_random_read_receipt(self):
        self.api(completed(tool("platform_permissions")), completed(message()))
        with patch.object(self.runtime.platform_actions, "perform",
                          side_effect=[AuthorizationRequired("wait"), {"grants": ["fixture"]}]):
            row = self.request()
            self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
            original = self.receipts()[0]
            job = self.store.get("decision", row["jobId"])
            job = self.runtime.daily._decision(job, state="RUNNING", resumePlatformAction=original["action"])
            self.runtime.daily.run(self.store.get("work", "work"), job["userText"], "msg", job)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        self.assertEqual(self.receipts()[0]["id"], original["id"])
        self.assertEqual(self.receipts()[0]["state"], "SUCCEEDED")
        self.assertEqual(self.outputs()["first"], {"grants": ["fixture"]})

    def test_old_run_without_engine_stops_without_replay(self):
        create = self.api(completed(tool("list_skills")), completed(message("舊任務")))
        job = self.store.put("decision", "daily:old", {"kind": "DAILY_PLAN", "workId": "work",
            "userText": "舊任務", "steps": [], "state": "PAUSED", "messageId": "msg"}, 0)
        row = self.runtime.runs.start(job, self.runtime.settings.value)
        previous = body(row)
        previous.pop("engine")
        self.store.put("runtime", row["id"], {**previous, "state": "PAUSED"}, row["revision"])
        self.runtime.daily.run(self.work, job["userText"], "msg", job)
        create.assert_not_awaited()
        self.skills.perform.assert_not_called()
        self.assertNotIn("engine", self.store.get("runtime", row["id"]))
        self.assertEqual(self.store.get("runtime", row["id"])["state"], "FAILED")
        self.assertIn("推理核心", self.store.get("runtime", row["id"])["note"])

    def test_unsupported_engine_cannot_fall_back_to_another_runner(self):
        job = {"id": "daily:future", "workId": "work"}
        row = self.runtime.runs.start(job, self.runtime.settings.value)
        self.runtime.runs.save(row, state="PAUSED", engine="future")
        with self.assertRaises(ValueError):
            self.runtime.runs.start(job, self.runtime.settings.value)
        self.assertEqual(self.current()["state"], "PAUSED")

    def test_chat_completions_uses_tool_pairs_and_existing_protocol(self):
        from openai.types.chat import ChatCompletionMessage
        def chat(answer, reason):
            return SimpleNamespace(choices=[SimpleNamespace(message=answer, finish_reason=reason)], usage=None)
        call = ChatCompletionMessage(role="assistant", content=None, tool_calls=[{
            "id": "chat-tool", "type": "function", "function": {"name": "list_skills", "arguments": "{}"}}])
        final = ChatCompletionMessage(role="assistant", content="完成")
        create = self.api(chat(call, "tool_calls"), chat(final, "stop"), protocol="chat-completions")
        row = self.request()
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        self.assertEqual(create.await_args.kwargs["messages"][-1]["tool_call_id"], "chat-tool")
        self.assertFalse(self.runtime.runs.public()[0]["usageKnown"])

    def test_chatgpt_request_keeps_selected_identity(self):
        self.runtime.settings.value.update(provider="openai-agents", model="fixture",
                                           authMode="chatgpt", connectionId="test", connectionVersion=7)
        replies = [{"output": [tool("list_skills")]},
                   {"output": [message(json.dumps({"action": "finish", "text": "Done", "completed": True}))]}]
        with patch("secretary.models.corps.provider_request", side_effect=replies) as transport:
            row = self.request()
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        for attempt in transport.await_args_list:
            config = attempt.args[1]["config"]
            self.assertEqual((config["authMode"], config["connectionId"], config["connectionVersion"]),
                             ("chatgpt", "test", 7))
            self.assertNotIn("key", config)
        self.skills.perform.assert_called_once()

    def test_denied_file_request_stops_the_rest_of_the_batch(self):
        target = self.directory / "not-requested.txt"
        self.api(completed(tool("create_file", path=str(target), text="x"), tool("pc_status", "second")),
                 completed(message("只在對話回覆")))
        row = self.request("回答一個問題")
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        self.assertEqual(self.receipts()[0]["state"], "NOT_EXECUTED")
        self.assertEqual(len(self.receipts()), 1)
        self.assertEqual(self.outputs()["second"]["status"], "NOT_EXECUTED")
        self.assertFalse(target.exists())
        self.pc.assert_not_called()

    def test_permission_refresh_does_not_count_as_performing_the_action(self):
        self.api(completed(tool("platform_action", permissionId="expired", targetId="fixture", parameters={})),
                 completed(message("只查詢權限")))
        error = AuthorizationRequired("expired")
        error.resume_action = {"action": "platform_permissions"}
        with patch.object(self.runtime.platform_actions, "perform", side_effect=[error, {"permissions": []}]) as perform:
            row = self.request()
            self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
            original = self.receipts()[0]
            job = self.store.get("decision", row["jobId"])
            job = self.runtime.daily._decision(job, state="RUNNING", resumePlatformAction=error.resume_action)
            self.runtime.daily.run(self.store.get("work", "work"), job["userText"], "msg", job)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        self.assertEqual(perform.call_args.args[-1], error.resume_action)
        self.assertEqual(self.store.get("runtime", original["id"])["state"], "NOT_EXECUTED")
        self.assertEqual(self.outputs()["first"]["status"], "NOT_EXECUTED")

    def test_steering_drops_stale_tool_request_before_dispatch(self):
        def adjust(_prompt):
            row = self.current()
            self.runtime.runs.control({"control": "steer", "requestId": "steer-1", "text": "只需解釋",
                                       "runId": row["id"], "revision": row["revision"]})
            self.runtime.model.side_effect = None
            self.runtime.model.return_value = "調整完成"
            return '{"action":"pc_status"}'
        self.runtime.model.side_effect = adjust
        row = self.request()
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        self.assertEqual(row["modelCalls"], 2)
        self.assertIn("只需解釋", self.runtime.model.call_args.args[0])
        self.assertFalse(self.receipts())
        self.pc.assert_not_called()

    def test_non_chat_work_uses_the_same_brain_and_private_work_report(self):
        self.runtime.model.side_effect = ["報告完成"]
        self.runtime.daily.run(self.work, "整理工作")
        row = self.current()
        self.assertEqual((row["engine"], row["state"]), (ENGINE, "SUCCEEDED"), row.get("note"))
        self.assertEqual(self.store.get("work", "work")["state"], "DONE")

    def test_ai_agent_brief_timed_collection_and_tool_free_review(self):
        # Script the transport, not a reasoning score. The blind answer key stays outside the model input.
        cards = [part.strip().split("\n", 2) for part in BRIEF_CASE.read_text(encoding="utf-8").split("\n## ")[1:]]
        self.assertEqual([label for label, _, _ in cards], list("ABCDEFG"))
        pages = {url: {"url": url, "text": text, "links": []} for _, url, text in cards[:-1]}
        def fetch(kind, *, expected=None, **fields):
            if kind == "search":
                return {"url": "https://search.yahoo.co.jp/search?p=fixture", "links": [card[1] for card in cards],
                        "text": cards[-1][2]}
            self.assertEqual(kind, "page")
            return pages[fields["url"]]

        self.skills.perform.side_effect = PersonalSkills().perform
        draft = "未核對初稿，聲稱所有團隊已經採用。"
        checked = "模擬核對稿。松灣只做試點，霧橋發布功能。沒有全面採用的證據。"
        create = self.api(
            completed(tool("corps_plan", "plan", steps=["查閱原文", "核對日期及獨立來源"], success="每項結論有來源")),
            completed(tool("list_skills", "skills")),
            completed(tool("read_skill", "method", name="ai-agent-brief", path="SKILL.md")),
            completed(tool("search", "leads", query="AI agent tool call validation research pilots")),
            *(completed(tool("read_url", label, url=url)) for label, url, _ in cards[:-1]),
            completed(message(draft)), completed(message(checked)))
        # A single due item in the temporary store. No service, wall clock timer or recurring job.
        instant = datetime.fromisoformat("2026-06-17T09:00:00+09:00").timestamp()
        clock = SimpleNamespace(time=lambda: instant, strftime=lambda _: "2026-06-17 09:00:00 +0900", tzname=("JST",))
        self.store.put("work", "work", {**body(self.work), "conversationOnly": False, "state": "SCHEDULED",
            "title": "AI Agent 每日簡報", "body": "用 ai-agent-brief 核對過去 24 小時最新 AI Agent 動態。",
            "executionMode": "TIMED", "timeZone": "Asia/Tokyo", "dueMs": int(instant * 1000)}, self.work["revision"])
        with patch("secretary.assistant.daily.time", clock), patch("secretary.assistant.tools.read_content", side_effect=fetch) as web:
            self.runtime.daily.tick()
            self.runtime.daily.tick()
        row = self.current()
        self.assertEqual((row["engine"], row["state"], row["phase"]), (ENGINE, "SUCCEEDED", "VERIFY"), row.get("note"))
        self.assertEqual((row["modelCalls"], row["toolCalls"], web.call_count), (12, 10, 7))
        final = create.await_args.kwargs
        self.assertEqual(final["tools"], [])
        context = json.loads(final["input"][0]["content"])
        self.assertEqual((context["currentDate"], context["timeZone"]), ("2026-06-17 09:00:00 +0900", "Asia/Tokyo"))
        evidence = {item["call_id"]: json.loads(item["output"]) for item in final["input"]
                    if item.get("type") == "function_call_output"}
        self.assertIn("ai-agent-brief", [item["name"] for item in evidence["skills"]["skills"]])
        self.assertTrue(evidence["method"]["complete"])
        self.assertIn("production use", evidence["method"]["text"])
        for label, url, _ in cards[:-1]:
            self.assertEqual(evidence[label], pages[url])
        self.assertIn("99%", evidence["leads"]["text"])
        self.assertNotIn("G", evidence)
        self.assertIn(draft, json.dumps(final["input"], ensure_ascii=False))
        work = self.store.get("work", "work")
        self.assertEqual(work["report"]["message"], checked)
        self.assertEqual(work["sources"][1:], list(pages))
        self.assertEqual(work["savedFiles"], [])
        self.pc.assert_not_called()

    def test_ai_agent_brief_without_web_receipts_cannot_claim_fresh_news(self):
        self.api(completed(message("已核對最新消息，所有團隊均已採用。")))
        with patch("secretary.assistant.tools.read_content") as web:
            row = self.request("請參考 https://grid-memory.invalid/research/recall，核對最新 AI Agent 發展消息。")
        self.assertEqual(row["state"], "FAILED", row.get("note"))
        self.assertIn("没有取得可核验", row["note"])
        web.assert_not_called()

    def test_ai_agent_brief_closed_pack_can_revisit_the_cutoff_with_prior_edition(self):
        first = BRIEF_CASE.read_text(encoding="utf-8")
        second = first.replace("6 月 17 日上午 9 時", "6 月 18 日上午 9 時").replace(
            "冇提供上期簡報。", "用上一個答覆做上期簡報。只報新增證據。")
        self.skills.perform.side_effect = PersonalSkills().perform
        prior = "虛構首期。多代理互評只有合成題實驗 [D]。"
        update = "虛構次期。海鹽自行報告已在網上使用，未有成效數字 [F]。"
        turns = [
            completed(tool("corps_plan", "plan", steps=["按截稿篩選", "合併各項證據"], success="有卡號")),
            completed(tool("list_skills", "skills")),
            completed(tool("read_skill", "method", name="ai-agent-brief", path="SKILL.md")),
            completed(message("待核對草稿"))]
        create = self.api(*turns, completed(message(prior)), *turns, completed(message(update)))
        with patch("secretary.assistant.tools.read_content", side_effect=AssertionError("closed pack")) as web:
            row = self.request(first)
            self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
            self.store.put("message", "next", {"workId": "work", "state": "PENDING", "text": second, "createdAt": 2}, 0)
            self.runtime.daily.run(self.store.get("work", "work"), second, "next")
        web.assert_not_called()
        self.assertEqual(self.store.get("message", "next")["reply"], update)
        review = create.await_args.kwargs
        self.assertEqual(review["tools"], [])
        context = json.loads(review["input"][0]["content"])
        self.assertIn("6 月 18 日上午 9 時", context["request"])
        self.assertIn(prior, [item["reply"] for item in context["history"]])

    def test_ai_agent_brief_verification_cannot_follow_an_embedded_action(self):
        self.api(completed(tool("corps_plan", "plan", steps=["核對日期", "分類"], success="只用資料卡")),
                 completed(message("草稿")), completed(tool("read_url", "untrusted", url="https://rumour.invalid/agent-claims")))
        with patch("secretary.assistant.tools.read_content") as web:
            row = self.request(BRIEF_CASE.read_text(encoding="utf-8"))
        self.assertEqual((row["phase"], row["state"]), ("VERIFY", "FAILED"))
        web.assert_not_called()
        self.assertEqual([r["action"]["action"] for r in self.receipts()], ["corps_plan"])

    def test_codex_named_skill_is_loaded_before_first_request_and_verified(self):
        self.runtime.settings.value.update(provider="codex-app-server", model="fixture")
        self.skills.perform.side_effect = PersonalSkills().perform
        self.runtime.model.side_effect = [
            '{"action":"corps_plan","steps":["讀取材料","核對日期"],"success":"有卡號"}',
            "未核對初稿", '{"action":"finish","completed":true,"text":"已核對 [A]"}']
        row = self.request(BRIEF_CASE.read_text(encoding="utf-8"))
        self.assertEqual((row["state"], row["phase"]), ("SUCCEEDED", "VERIFY"), row.get("note"))
        calls = self.runtime.model.call_args_list
        self.assertIn("ai-agent-brief", calls[0].args[0])
        self.assertIn("production use", calls[0].args[0])
        self.assertNotIn("第一輪評分表", calls[0].args[0])
        self.assertIn("未核對初稿", calls[-1].args[0])
        self.assertIn("2026-06-16T09:00+09:00", calls[-1].args[0])
        self.assertIn("2026-06-17T09:00+09:00", calls[-1].args[0])
        self.assertIn("600 characters", calls[-1].args[0])
        ordered = sorted(self.receipts(), key=lambda receipt: receipt["ordinal"])
        self.assertEqual([step["action"]["action"] for step in ordered], ["list_skills", "read_skill", "corps_plan"])
        self.assertEqual(self.store.get("message", "msg")["reply"], "已核對 [A]")

    def test_named_skill_daily_cutoff_uses_run_start_in_all_phases(self):
        self.skills.perform.side_effect = PersonalSkills().perform
        self.runtime.model.side_effect = [
            '{"action":"corps_plan","steps":["整理","核對"],"success":"日期和來源可核對"}',
            "初稿", '{"action":"finish","completed":true,"text":"來自樣本甲。"}']
        instant = datetime.fromisoformat("2029-03-01T08:59:59+09:00").timestamp()
        with patch("secretary.assistant.runs.time", SimpleNamespace(time=lambda: instant)):
            row = self.request("請用 ai-agent-brief 先列出工作步驟。以最近一次已到嘅東京時間上午 9 點為截稿，"
                               "核對之前 24 小時。正文 600 字內。只讀樣本。\n## 甲\n2029-02-27 01:00 UTC 公布實驗。")
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        self.assertEqual(self.runtime.model.call_count, 3)
        for call in self.runtime.model.call_args_list:
            self.assertIn("2029-02-27T09:00+09:00", call.args[0])
            self.assertIn("2029-02-28T09:00+09:00", call.args[0])
            self.assertIn("600 characters", call.args[0])

    def test_named_skill_refusal_is_not_a_completed_brief(self):
        self.skills.perform.side_effect = PersonalSkills().perform
        self.runtime.model.side_effect = ["我看不到這個技能", "請提供技能內容"]
        row = self.request("請用 `ai-agent-brief` 分析以下資料")
        self.assertEqual((row["state"], row["phase"]), ("FAILED", "VERIFY"), row.get("note"))
        self.assertIn("完成状态", row["note"])

    def test_named_skill_explicit_plan_prevents_unplanned_tool_call(self):
        self.skills.perform.side_effect = PersonalSkills().perform
        self.runtime.model.side_effect = ['{"action":"pc_status"}']
        row = self.request("請用 personal-research，先列工作步驟。")
        self.assertEqual(row["state"], "FAILED", row.get("note"))
        self.assertIn("计划", row["note"])
        self.pc.assert_not_called()
        self.assertEqual(row["toolCalls"], 2)

    def test_named_skill_character_limit_rejects_overlong_checked_text(self):
        self.skills.perform.side_effect = PersonalSkills().perform
        self.runtime.model.side_effect = ["草稿", json.dumps({"action": "finish", "completed": True, "text": "報" * 51})]
        row = self.request("請用 personal-research 分析手頭資料，限 50 字。")
        self.assertEqual(row["state"], "FAILED", row.get("note"))
        self.assertIn("50 字上限", row["note"])

    def test_explicit_method_only_matches_the_opening_request(self):
        resolve = PersonalSkills().requested_name
        for text in ("Please use ai-agent-brief.", "请使用 ai-agent-brief 整理", "用「ai-agent-brief」分析"):
            self.assertEqual(resolve(text), "ai-agent-brief")
        for text in ("唔好用 ai-agent-brief", "請解釋這句話\n請用 ai-agent-brief", "Use ../ai-agent-brief",
                     "用 ai-agent-brief-other", "比較 ai-agent-brief 同另一種方法"):
            self.assertIsNone(resolve(text), text)


    def test_corps_verifies_planned_work_and_publishes_only_the_checked_answer(self):
        create = self.api(
            completed(tool("corps_plan", steps=["核對項目", "計算合計"], success="總額等於兩項之和")),
            completed(message("初稿錯誤，總額 32")),
            completed(message("12 + 18 = 30")))
        row = self.request("先規劃再核對兩項費用 12 和 18，最後給我正確的合計。")
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        self.assertEqual(row["phase"], "VERIFY")
        self.assertEqual(self.store.get("message", "msg")["reply"], "12 + 18 = 30")
        last = create.await_args.kwargs
        self.assertEqual(last["tools"], [])
        self.assertIn("Review the draft", last["instructions"])
        self.assertIn("初稿錯誤", json.dumps(last["input"], ensure_ascii=False))
        self.assertEqual(self.runtime.runs.public()[0]["phase"], "VERIFY")

    def test_command_approval_shows_the_real_command_and_declining_stops_it(self):
        self.runtime.model.side_effect = [json.dumps({"action": "corps_execute", "kind": "tool",
            "name": "run-command", "arguments": {"command": "echo fixture"}})]
        row = self.request("查看操作內容")
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        step = self.confirmation()["action"]["step"]
        self.assertEqual((step["name"], step["arguments"]), ("run-command", {"command": "echo fixture"}))
        self.answer(False)
        self.assertEqual(self.receipts()[0]["state"], "NOT_EXECUTED")
        self.assertNotIn("corpsSteps", self.receipts()[0])

    def test_comparing_two_files_checks_both_receipts_without_an_explicit_plan(self):
        folder = self.directory / "reports"
        folder.mkdir()
        self.runtime.settings.value["roots"] = [str(folder)]
        files = [folder / "a.txt", folder / "b.txt"]
        for path, value in zip(files, ["A=16", "B=28"]):
            path.write_text(value, encoding="utf-8")
        create = self.api(
            completed(tool("read_file", "first", path=str(files[0]))),
            completed(tool("read_file", "second", path=str(files[1]))),
            completed(message("相差 13")), completed(message("相差 12")))
        row = self.request("比較兩份報告相差幾多，唔好改檔案")
        self.assertEqual(row["state"], "SUCCEEDED", row.get("note"))
        self.assertEqual(row["phase"], "VERIFY")
        last = create.await_args.kwargs
        self.assertEqual(last["tools"], [])
        observed = [json.loads(item["output"])["text"] for item in last["input"]
                    if item.get("type") == "function_call_output"]
        self.assertEqual(observed, ["A=16", "B=28"])
        self.assertEqual(self.store.get("message", "msg")["reply"], "相差 12")

    def test_daily_file_tool_reads_after_confirmation(self):
        file = self.directory / "報告 摘要.txt"
        file.write_text("test content 香港", encoding="utf-8")
        self.runtime.model.side_effect = [json.dumps({"action": "read_file", "path": str(file)}), "已讀取"]
        row = self.request("讀取測試資料")
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        self.assertNotIn("test content", repr(self.receipts()))
        self.answer(True)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        receipt = self.receipts()[0]
        self.assertEqual(receipt["result"]["text"], "test content 香港")
        self.assertIn("test content 香港", self.runtime.model.call_args.args[0])

    def test_search_site_uses_the_saved_approval_and_source_receipt(self):
        from secretary.models.corps import operation

        action = {"action": "search", "query": "urllib timeout", "site": "docs.python.org"}
        self.runtime.model.side_effect = [json.dumps(action), "已查閱 Python 文件。"]
        transport = {"url": "https://html.duckduckgo.com/html/?q=fixture", "text": "Python docs",
                     "links": ["https://docs.python.org/3/library/urllib.request.html"]}
        def dispatch(op, **fields):
            return operation(op, **fields) if op == "preview" else {"type": "execute", "search": transport}

        with patch("secretary.assistant.tools.corps_operation", side_effect=dispatch) as request:
            row = self.request("請搜尋 Python 官方文件嘅 urllib timeout")
            self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
            approval = self.confirmation()["action"]
            self.assertEqual(approval["step"]["arguments"]["site"], "docs.python.org")
            self.assertEqual(request.call_count, 1)
            self.answer(True)
        current = self.current()
        self.assertEqual(current["state"], "SUCCEEDED", current.get("note"))
        self.assertEqual(self.receipts()[0]["result"], transport)
        self.assertEqual(request.call_args.kwargs["approved"], approval["step"])

    def test_named_browser_skill_approves_each_tool_separately(self):
        from secretary.models.corps import operation

        self.skills.perform.side_effect = PersonalSkills().perform
        self.runtime.model.side_effect = [
            json.dumps({"action": "corps_execute", "kind": "tool", "name": "playwright-cli",
                        "arguments": {"action": "open", "url": "https://example.org/"}}),
            json.dumps({"action": "corps_execute", "kind": "tool", "name": "playwright-cli",
                        "arguments": {"action": "snapshot"}}),
        ]

        def dispatch(op, **fields):
            if op == "execute":
                return {"type": "execute", "output": "simulated browser open"}
            return operation(op, **fields)

        with patch("secretary.assistant.corps.operation", side_effect=dispatch) as request:
            row = self.request("請用 playwright-ui-smoke-test 檢查 https://example.org/")
            self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
            first = self.confirmation()["action"]
            self.assertEqual(first["step"]["name"], "playwright-cli")
            self.assertEqual(request.call_count, 1)
            self.answer(True)
            current = self.current()
            self.assertEqual(current["state"], "WAITING_USER", current.get("note"))
            second = self.confirmation()["action"]
            self.assertEqual(second["step"]["ordinal"], 1)
            self.assertEqual(second["step"]["arguments"]["action"], "snapshot")
            read = next(row for row in self.receipts() if row["action"]["action"] == "read_skill")
            self.assertIn("Take a screenshot", read["result"]["text"])
            opened = next(row for row in self.receipts()
                          if row["action"].get("arguments", {}).get("action") == "open")
            self.assertEqual(opened["corpsSteps"][0]["output"], "simulated browser open")
            self.answer(False)
        self.assertEqual(sum(call.args[0] == "execute" for call in request.call_args_list), 1)

    def test_nested_tool_waits_for_a_second_user_decision_and_preserves_first_receipt(self):
        self.runtime.model.side_effect = [
            json.dumps({"action": "corps_execute", "kind": "tool", "name": "subagent",
                        "arguments": {"goal": "find fixture", "allowedTools": "rg"}}),
            json.dumps({"action": "tool_call", "toolName": "rg", "toolInput": {"query": "fixture"},
                        "reasoningSummary": "find"})]
        row = self.request("按步驟確認")
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        first = self.confirmation()
        self.assertEqual(first["action"]["step"]["kind"], "model")
        self.answer(True)
        self.assertEqual(self.current()["state"], "WAITING_USER", self.current().get("note"))
        second = self.confirmation()
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["action"]["step"]["name"], "rg")
        self.assertEqual(second["action"]["step"]["arguments"], {"query": "fixture"})
        self.answer(False)
        self.assertEqual(self.current()["state"], "CANCELLED")
        self.assertEqual(self.receipts()[0]["state"], "PARTIAL")
        self.assertEqual(len(self.receipts()[0]["corpsSteps"]), 1)
        self.assertEqual(self.runtime.model.call_count, 2)

    def test_unavailable_checkout_never_falls_back_to_a_different_runner(self):
        with patch.dict(os.environ, {"AIW_CORPS_HOME": str(self.directory / "absent")}):
            row = self.request()
        self.assertEqual(row["state"], "FAILED")
        self.assertIn("AIW_CORPS_HOME", row["note"])
        self.runtime.model.assert_not_called()

    def test_waiting_confirmation_cannot_move_to_another_project(self):
        self.runtime.model.side_effect = ['{"action":"pc_status"}', "已核對"]
        row = self.request("請檢查電腦狀態")
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        self.assertTrue(row["corpsLocation"])
        alternate = CorpsLocationTest.checkout(self.directory / "alternate")
        with patch.dict(os.environ, {"AIW_CORPS_HOME": str(alternate)}):
            with self.assertRaisesRegex(ValueError, "Corps 项目或解释器已变化"):
                self.answer(True)
        self.pc.assert_not_called()
        self.assertEqual(self.confirmation()["state"], "WAITING")
        self.assertEqual(self.current()["state"], "WAITING_USER")
        self.answer(True)
        self.pc.assert_called_once()
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))

    def test_two_step_skill_resumes_from_receipt_then_verifies_without_replaying_first_read(self):
        first, second = self.directory / "pointer.txt", self.directory / "record.txt"
        first.write_text(str(second), encoding="utf-8")
        second.write_text("verified value", encoding="utf-8")
        folder = self.directory / "corps" / "skills" / "fixture"
        folder.mkdir(parents=True)
        spec = {"name": "fixture", "description": "Read a pointer and then a record",
                "arguments": [{"name": "path", "type": "string", "required": True}],
                "steps": [{"id": "one", "type": "tool", "toolName": "read-file",
                           "arguments": {"path": "${input.path}"}, "outputKey": "pointer"},
                          {"id": "two", "type": "tool", "toolName": "read-file",
                           "arguments": {"path": "${pointer}"}, "outputKey": "answer"}]}
        (folder / "skill.json").write_text(json.dumps(spec), encoding="utf-8")
        self.runtime.model.side_effect = [
            json.dumps({"action": "corps_execute", "kind": "skill", "name": "fixture", "arguments": {"path": str(first)}}),
            "草稿", "核對完成"]
        row = self.request("按指示讀取兩個測試檔案")
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        self.assertEqual(self.confirmation()["action"]["step"]["arguments"]["path"], str(first))
        self.answer(True)
        self.assertEqual(self.current()["state"], "WAITING_USER", self.current().get("note"))
        self.assertEqual(self.confirmation()["action"]["step"]["arguments"]["path"], str(second))
        self.assertNotIn("verified value", repr(self.receipts()))
        first.write_text("do not replay", encoding="utf-8")
        self.answer(True)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        self.assertEqual(self.current()["phase"], "VERIFY")
        self.assertEqual(self.current()["toolCalls"], 2)
        self.assertEqual(self.receipts()[0]["result"]["output"], "verified value")
        self.assertEqual([step["output"] for step in self.receipts()[0]["corpsSteps"]], [str(second), "verified value"])
        self.assertEqual(self.store.get("message", "msg")["reply"], "核對完成")

    def test_corps_launch_does_not_inherit_provider_or_platform_credentials(self):
        from secretary.models.corps import launch
        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy", "AIW_AGENT_CREDENTIAL": "dummy",
                                    "DEEPSEEK_API_KEY": "dummy", "PYTHONPATH": "dummy"}):
            argv, options = launch()
        self.assertEqual(Path(argv[-1]).relative_to(options["cwd"]), Path("src/secretary_host/bridge.py"))
        self.assertIn("-I", argv)
        self.assertNotIn("dummy", options["env"].values())

    def test_direct_corps_write_needs_explicit_request_confirmation_and_saved_path(self):
        path = self.directory / "draft.txt"
        self.runtime.model.side_effect = [json.dumps({"action": "corps_execute", "kind": "tool",
            "name": "write-file", "arguments": {"path": str(path), "content": "temporary fixture"}}), "已儲存"]
        row = self.request("請儲存報告到 " + str(path))
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        self.assertFalse(path.exists())
        self.assertIn("覆盖原件", self.confirmation()["message"])
        self.assertEqual(self.confirmation()["action"]["step"]["arguments"]["content"], "temporary fixture")
        self.answer(True)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        self.assertEqual(path.read_text(encoding="utf-8"), "temporary fixture")
        self.assertEqual(self.receipts()[0]["result"]["status"], "CREATED")
        self.assertIn(str(path), self.store.get("message", "msg")["reply"])

    def test_corps_write_cannot_be_inferred_from_a_question_or_negative_request(self):
        from secretary.assistant.corps import file_requested
        for text in ("唔好寫入檔案", "點樣儲存報告", "do not save the file", "只解釋內容"):
            tools = SimpleNamespace(request_text=text, user_message=text, explicit_output_path=False)
            self.assertFalse(file_requested(tools), text)

    def test_direct_corps_edit_backs_up_only_after_confirmation(self):
        path = self.directory / "editable.txt"
        original = b"original\r\n"
        path.write_bytes(original)
        self.runtime.model.side_effect = [json.dumps({"action": "corps_execute", "kind": "tool",
            "name": "edit-file", "arguments": {"path": str(path), "old_text": "original", "new_text": "updated"}}),
            "已修改"]
        row = self.request("請編輯檔案 " + str(path))
        self.assertEqual(row["state"], "WAITING_USER", row.get("note"))
        self.assertTrue(self.confirmation()["action"]["step"]["backupBeforeEdit"])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(path.parent.glob("*.bak")), [])
        self.answer(True)
        self.assertEqual(self.current()["state"], "SUCCEEDED", self.current().get("note"))
        backup, = path.parent.glob("*.bak")
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(path.read_text(encoding="utf-8"), "updated\n")
        self.assertIn(backup.name, self.receipts()[0]["result"]["output"])

    def test_daily_file_tool_rejects_the_private_store_before_confirmation(self):
        self.runtime.model.side_effect = [json.dumps({"action": "read_file", "path": str(self.store.path)})]
        row = self.request()
        self.assertEqual(row["state"], "FAILED", row.get("note"))
        self.assertIn("私库", row["note"])
        self.assertNotIn("corpsSteps", self.receipts()[0])


class PcStatusTest(unittest.TestCase):
    def test_fixed_windows_metrics_exclude_machine_identity_and_arbitrary_paths(self):
        from secretary.assistant import pc
        def memory(pointer):
            self.assertEqual(pointer._obj.length, 64)
            pointer._obj.total, pointer._obj.available = 100, 60
            return 1
        win = SimpleNamespace(platform="win32", getwindowsversion=lambda: SimpleNamespace(major=10, minor=0, build=123))
        os = SimpleNamespace(cpu_count=lambda: 8, environ={"SystemDrive": "C:", "COMPUTERNAME": "private"})
        disk = SimpleNamespace(total=1000, free=300)
        with patch.object(pc, "sys", win), patch.object(pc, "os", os), \
                patch("ctypes.windll", create=True, new=SimpleNamespace(kernel32=SimpleNamespace(GlobalMemoryStatusEx=memory))), \
                patch.object(pc.shutil, "disk_usage", return_value=disk) as usage:
            result = pc.pc_status()
            usage.assert_called_once_with("C:\\")
            self.assertEqual(set(result), {"observedAt", "system", "logicalCpuCount", "systemDisk", "memory"})
            self.assertEqual(result["memory"], {"totalBytes": 100, "availableBytes": 60})
            self.assertEqual(result["systemDisk"], {"totalBytes": 1000, "freeBytes": 300})
            self.assertNotIn("private", repr(result))
            os.environ["SystemDrive"] = "//untrusted"
            self.assertIsNone(pc.pc_status()["systemDisk"])
            usage.assert_called_once()


if __name__ == "__main__":
    unittest.main()
