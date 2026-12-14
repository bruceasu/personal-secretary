"""Private foreground-independent reminders for confirmed, conversation-linked wishes."""

import time

from secretary.platform.client import PlatformError


class WishWatch:
    def __init__(self, selected_goals, store, stop):
        self.goals = selected_goals
        self.store = store
        self.stop = stop
        self.checked = {}

    @staticmethod
    def noteworthy(progress, assignment):
        execution = assignment.get("execution") or {}
        run = execution.get("executionId")
        if progress.get("deleted"):
            return "", ""
        if execution.get("commandApprovalPending"):
            return "COMMAND_APPROVAL", execution.get("commandApprovalId") or run
        if execution.get("state") == "COMPLETED":
            return "DELIVERED", run
        if execution.get("state") in {"FAILED", "STOPPED", "PAUSED"}:
            return "BLOCKED", run
        question = progress.get("question") or {}
        if question and question.get("answer") is None:
            return "CLARIFICATION", question["questionId"]
        if assignment.get("project"):
            return "READY_TO_ASSIGN", assignment["adviceId"]
        return "", ""

    def poll(self):
        if not self.goals.enabled():
            return
        records = {row["requestId"]: row for row in self.store.list("decision")
                   if row.get("kind") == "SELECTED_GOAL" and row.get("state") == "RECORDED" and row.get("workId")}
        self.checked = {key: checked for key, checked in self.checked.items() if key in records}
        if not records:
            return
        request = min(records, key=lambda key: self.checked.get(key, 0))
        now = time.monotonic()
        if request in self.checked and now - self.checked[request] < 30:
            return
        self.checked[request] = now
        try:
            progress = self.goals.follow(request, "progress")
            if self.stop.is_set():
                return
            assignment = self.goals.follow(request, "assignment") if not progress.get("deleted") else {}
            event, target = self.noteworthy(progress, assignment)
        except (PlatformError, ValueError, TypeError, KeyError):
            return
        with self.store.lock:
            if self.stop.is_set():
                return
            original = self.store.get("decision", "goal:" + request)
            if not original or not original.get("workId") or not self.goals.enabled():
                return
            key = "wish-notice:" + request
            before = self.store.get("decision", key)
            if before and (before["event"], before["target"]) == (event, target):
                return
            self.store.put("decision", key, {"kind": "WISH_NOTICE", "requestId": request,
                "workId": original["workId"], "event": event, "target": target,
                "unread": bool(event), "createdAt": int(time.time() * 1000)},
                before["revision"] if before else 0)

    def mark_read(self, request, revision):
        key = "wish-notice:" + request
        row = self.store.get("decision", key)
        if not row or row["kind"] != "WISH_NOTICE" or row["revision"] != revision:
            raise ValueError("提醒已经更新，请刷新后重新查看。")
        if not row["unread"]:
            return row
        value = {name: item for name, item in row.items() if name not in {"id", "revision"}}
        return self.store.put("decision", key, {**value, "unread": False}, revision)
