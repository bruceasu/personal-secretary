import hashlib
import os
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from secretary.assistant.corps import CorpsNotExecuted, catalog, preview
from secretary.assistant.files import FileNotExecuted, restore_from_receipt
from secretary.assistant.tools import ConfirmationRequired, DailyTools
from secretary.models import corps
from secretary.models.corps_run import definitions
from secretary.storage.sqlite import SQLiteStore


class CorpsContentTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(corps, "_workers_stopping", False))
        folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.addCleanup(corps.close_workers)
        self.output = folder / "output"
        self.output.mkdir()
        store = SQLiteStore(folder / "private", "content-test", "content-agent")
        self.addCleanup(store.close)
        settings = SimpleNamespace(directory=folder / "private" / "settings",
                                   value={"roots": [str(self.output)]})
        self.tools = DailyTools(settings, "Please edit and save the file", store=store)
        self.tools.corps_location = corps.location()[2]

    @patch.object(corps, "launch", side_effect=AssertionError("Daily file tools must run locally"))
    def test_local_publication_preserves_draft_and_restore_receipts(self, _launch):
        original = self.output / "example.txt"
        created = self.tools.perform({"action": "create_file", "path": str(original), "text": "first\r\n"})
        self.assertEqual(created["status"], "CREATED")
        read = self.tools.perform({"action": "read_file", "path": str(original)})
        draft = self.tools.perform({"action": "prepare_edit", "path": str(original),
                                    "expectedVersion": read["version"], "edits": [{"old": "first", "new": "second"}]})
        self.assertEqual(original.read_bytes(), b"first\r\n")
        self.assertEqual(Path(draft["path"]).read_bytes(), b"second\r\n")
        receipt = self.tools.store.get("decision", "file-op:" + draft["operationId"])
        self.assertEqual(receipt["state"], "SUCCEEDED")
        restored = self.tools.perform({"action": "restore_file", "operationId": draft["operationId"],
                                       "expectedCurrentVersion": read["version"]})
        self.assertEqual(Path(restored["path"]).read_bytes(), b"first\r\n")

    def test_collision_preserves_bytes_and_records_that_publication_did_not_run(self):
        target = self.output / "existing.txt"
        target.write_bytes(b"prior version")
        with self.assertRaises(FileNotExecuted):
            self.tools.files.publish(target, b"later version", "CREATED")
        self.assertEqual(target.read_bytes(), b"prior version")
        result, = [row for row in self.tools.store.list("decision") if row["kind"] == "FILE_OPERATION"]
        self.assertEqual(result["state"], "NOT_EXECUTED")
        self.assertEqual(list(self.output.glob(".aiw-draft-*")), [])

    def test_daily_tools_have_canonical_read_and_search_entries(self):
        listed = {(item["kind"], item["name"]) for item in catalog({}, self.tools)["items"]}
        for native, daily in (("read-file", "read_file"), ("list-files", "list_files"), ("web-fetch", "read_url"),
                              ("web-search", "search"), ("search-engine", "search")):
            with self.subTest(native=native):
                self.assertNotIn(("tool", native), listed)
                with self.assertRaisesRegex(CorpsNotExecuted, daily):
                    preview({"kind": "tool", "name": native, "arguments": {}}, [], self.tools)
        self.assertIn(("tool", "edit-file"), listed)
        self.assertIn(("tool", "rg"), listed)
        self.assertNotIn("apply_edit", definitions())

    @patch.object(corps, "launch", side_effect=AssertionError("Directory tools must run locally"))
    def test_directory_tools_enforce_scope_and_skip_sensitive_descendants(self, _launch):
        descendant = self.output / "nested"
        descendant.mkdir()
        (descendant / "example.txt").write_text("first\nexact match\n", encoding="utf-8")
        (self.output / ".env").write_text("exact secret", encoding="utf-8")
        outside = self.output.with_name("outside")
        outside.mkdir()
        (outside / "outside.txt").write_text("exact outside", encoding="utf-8")
        try:
            (self.output / "link").symlink_to(outside, target_is_directory=True)
        except OSError:
            pass

        listed = self.tools.perform({"action": "list_files", "path": str(self.output), "recursive": True})
        self.assertEqual({entry["path"] for entry in listed["entries"]}, {"nested", "nested/example.txt"})
        search = {"action": "search_files", "path": str(self.output), "query": "exact"}
        self.assertEqual(self.tools.perform(search)["matches"], [
            {"path": "nested/example.txt", "line": 2, "text": "exact match"}])
        with self.assertRaises(ConfirmationRequired) as approval:
            self.tools.perform({**search, "path": str(outside)})
        result = self.tools.perform(approval.exception.action, approved=True)
        self.assertEqual(result["matches"][0]["path"], "outside.txt")

    def test_site_search_requires_approval_for_the_exact_query(self):
        action = {"action": "search", "query": "urllib", "site": "docs.python.org", "limit": 3}
        with self.assertRaises(ConfirmationRequired) as approval:
            self.tools.perform(action)
        self.assertEqual(self.tools.sources, [])
        approved = approval.exception.action
        self.assertEqual(approved["step"]["name"], "web-search")
        self.assertEqual(approved["step"]["arguments"], {"query": "urllib", "site": "docs.python.org", "limit": 3})
        result = {"url": "https://lite.duckduckgo.com/lite/?q=fixture", "text": "fixture", "links": []}
        with patch("secretary.assistant.tools.corps_operation", return_value={"search": result}) as dispatch:
            self.assertEqual(self.tools.perform(approved, approved=True), result)
        self.assertEqual(dispatch.call_args.kwargs["approved"], approved["step"])
        self.assertEqual(self.tools.sources, [result["url"]])

    def test_default_search_keeps_the_public_reader(self):
        result = {"url": "https://html.duckduckgo.com/html/?q=fixture", "text": "fixture", "links": []}
        with patch("secretary.assistant.tools.read_content", return_value=result) as read:
            self.assertEqual(self.tools.perform({"action": "search", "query": "fixture"}), result)
        read.assert_called_once_with("search", expected=self.tools.corps_location, query="fixture", searchEngine="duckduckgo")
        with self.assertRaisesRegex(ValueError, "搜索内容为空或过长"):
            corps.read_content("search", query=" ", searchEngine="duckduckgo")

    def test_application_catalog_owns_specialized_tools_but_not_browser_primitives(self):
        from secretary.assistant.applications import APPLICATION_TOOLS, APPLICATION_TOOLS_DIR
        from secretary.assistant.skills import PersonalSkills

        generic = {item["name"] for item in catalog({}, self.tools)["items"]}
        application = {item["name"] for item in catalog({"action": "application_catalog"}, self.tools)["items"]}
        self.assertEqual(application, set(APPLICATION_TOOLS))
        self.assertTrue(generic.isdisjoint(application))
        self.assertIn("playwright-cli", generic)
        target = {"kind": "skill", "name": "playwright-ui-smoke-test", "arguments": {"url": "https://example.org"}}
        with self.assertRaisesRegex(CorpsNotExecuted, "没有在秘书中登记"):
            preview({**target, "action": "application_execute"}, [], self.tools)
        for name in APPLICATION_TOOLS:
            self.assertTrue((APPLICATION_TOOLS_DIR / name / "tool.yaml").is_file())
            self.assertFalse((corps.project_root() / "src" / "builtin" / "tools" / name / "tool.yaml").exists())
        skills = PersonalSkills().list_skills()["skills"]
        by_name = {item["name"]: item for item in skills}
        converted = {"generate-import-control-and-run", "playwright-ui-smoke-test",
                     "sql-assistant", "youtube-transcript-and-summarize"}
        self.assertTrue(converted <= by_name.keys())
        self.assertTrue(all(by_name[name]["description"] for name in converted))
        self.assertEqual(list(PersonalSkills().root.glob("*/skill.yaml")), [])

    def test_moved_transcript_uses_its_real_entry_point_without_network(self):
        from secretary.assistant.applications import APPLICATION_TOOLS_DIR

        target = {"action": "application_execute", "kind": "tool", "name": "youtube-transcript",
                  "arguments": {"input": "dQw4w9WgXcQ", "dry_run": "true",
                                "output_dir": str(self.output / "transcripts")}}
        with self.assertRaises(ConfirmationRequired) as approval:
            preview(target, [], self.tools)
        step = approval.exception.action["step"]
        self.assertEqual(Path(step["source"]), APPLICATION_TOOLS_DIR / "youtube-transcript")
        reply = corps.operation("execute", expected=self.tools.corps_location, target=target, trail=[], approved=step)
        result = json.loads(reply["output"])
        self.assertTrue(result["dryRun"])
        self.assertFalse((self.output / "transcripts").exists())

    def edit_fixture(self):
        original = self.output / "editable.txt"
        original.write_bytes(b"edited")
        backup = self.output / ".editable.txt.corps-fixture.bak"
        backup.write_bytes(b"original")
        self.tools.run_id = "fixture-run"
        self.tools.tool_receipt = "fixture-receipt"
        identity = self.tools.files.record_corps_edit(str(original), {
            "backupPath": str(backup), "beforeVersion": hashlib.sha256(b"original").hexdigest(),
            "afterVersion": hashlib.sha256(b"edited").hexdigest()})
        runtime = SimpleNamespace(settings=self.tools.settings, store=self.tools.store)
        return original, backup, runtime, "file-op:" + identity

    @unittest.skipUnless(os.name == "nt", "Exclusive restore is currently available on Windows.")
    def test_restore_replaces_only_the_recorded_edit_and_replays_the_receipt(self):
        original, backup, runtime, identity = self.edit_fixture()
        request = str(uuid.uuid4())
        result = restore_from_receipt(runtime, identity, request)
        self.assertEqual(result["status"], "RESTORED")
        self.assertEqual(original.read_bytes(), b"original")
        receipt = runtime.store.get("decision", "file-op:" + result["operationId"])
        self.assertEqual(Path(receipt["backup"]).read_bytes(), b"edited")
        self.assertEqual(backup.read_bytes(), b"original")
        self.assertEqual(restore_from_receipt(runtime, identity, request), result)

    def test_restore_after_a_new_edit_saves_a_copy_and_keeps_later_bytes(self):
        original, _backup, runtime, identity = self.edit_fixture()
        original.write_bytes(b"later edits")
        request = str(uuid.uuid4())
        result = restore_from_receipt(runtime, identity, request)
        self.assertEqual(result["status"], "DRAFT_READY")
        self.assertEqual(Path(result["path"]).read_bytes(), b"original")
        self.assertEqual(original.read_bytes(), b"later edits")
        self.assertEqual(restore_from_receipt(runtime, identity, request), result)

    def test_restore_rejects_a_changed_backup(self):
        original, backup, runtime, identity = self.edit_fixture()
        backup.write_bytes(b"invalid backup")
        with self.assertRaisesRegex(ValueError, "备份校验失败"):
            restore_from_receipt(runtime, identity, str(uuid.uuid4()))
        self.assertEqual(original.read_bytes(), b"edited")
