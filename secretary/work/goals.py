"""An explicitly selected goal projection. Unknown sends are queried, never replayed."""

import base64
import hashlib
import json
import re
import uuid

from secretary.platform.client import PlatformError
from secretary.storage.sqlite import encode


class SelectedGoals:
    FILE_LIMIT = 2 * 1024 * 1024
    CHUNK_LIMIT = 20 * 1024

    def __init__(self, store, platform, enabled):
        self.store, self.platform, self.enabled = store, platform, enabled

    def preview(self, selected_goal, necessary_context="", acceptance="", work_id=None, attachments=None):
        values = {"selectedGoal": selected_goal, "necessaryContext": necessary_context, "acceptance": acceptance}
        if any(not isinstance(v, str) or len(v) > 8000 or "\0" in v for v in values.values()) or not selected_goal.strip():
            raise ValueError("Select a bounded goal and only necessary context")
        if attachments is not None:
            if not isinstance(attachments, list) or len(attachments) > 5:
                raise ValueError("Select up to five attachments.")
            for file in attachments:
                if not isinstance(file, dict) or set(file) != {"filename", "size", "sha256"}:
                    raise ValueError("Invalid selected attachment.")
                name = file["filename"]
                if (not isinstance(name, str) or not name.strip() or len(name.encode("utf-16-le")) > 512
                        or name in {".", ".."} or re.search(r"[\\/\x00-\x1f\x7f-\x9f]", name)
                        or type(file["size"]) is not int or not 1 <= file["size"] <= self.FILE_LIMIT
                        or not isinstance(file["sha256"], str) or not re.fullmatch("[0-9a-f]{64}", file["sha256"])):
                    raise ValueError("Invalid name, size or digest for a selected attachment.")
            if sum(file["size"] for file in attachments) > self.FILE_LIMIT:
                raise ValueError("Selected attachments exceed the 2 MiB combined limit.")
            if attachments:
                values["attachments"] = attachments
        raw = encode(values)
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        request = str(uuid.uuid4())
        body = {"requestId": request, "projectionJson": raw, "digest": digest}
        if len(encode(body).encode("utf-8")) > 32768:
            raise ValueError("Selected goal envelope exceeds 32768 bytes")
        association = {}
        if work_id is not None:
            work = self.store.get("work", work_id)
            if work is None or work.get("state") == "TRASHED" or work.get("conversationHidden"):
                raise ValueError("Select an available conversation")
            association["workId"] = work_id
            association["title"] = selected_goal.strip().splitlines()[0][:80]
        self.store.put("decision", "goal:" + request, {**body, **association, "kind": "SELECTED_GOAL", "state": "PREVIEWED"}, 0)
        return body

    def _record(self, request):
        if str(uuid.UUID(request)) != request:
            raise ValueError("Canonical original request ID required")
        row = self.store.get("decision", "goal:" + request)
        if row is None or row.get("kind") != "SELECTED_GOAL":
            raise ValueError("Preview the exact selected projection first")
        return row

    def _identity(self, send=None):
        if not self.enabled():
            raise ValueError("Explicit local enablement required")
        send = self.platform.request if send is None else send
        identity = send("/identity")
        if identity.get("ownerId") != self.store.owner or identity.get("agentId") != self.store.worker:
            raise ValueError("Authenticated private owner/Worker changed")
        self.store.bind_platform(identity["platformInstanceId"])
        return identity

    def _save(self, row, state, **extra):
        values = {k: v for k, v in row.items() if k not in {"id", "revision"}}
        return self.store.put("decision", row["id"], {**values, **extra, "state": state}, row["revision"])

    def _confirm(self, row, receipt):
        expected = {"requestId": row["requestId"], "digest": row["digest"], "ownerId": self.store.owner,
                    "agentId": self.store.worker, "platformInstanceId": row["platformInstanceId"], "state": "RECORDED"}
        if (not isinstance(receipt, dict) or any(receipt.get(k) != v for k, v in expected.items())
                or not isinstance(receipt.get("goalId"), str) or not receipt["goalId"].strip()
                or row.get("receipt", {}).get("goalId") not in (None, receipt["goalId"])):
            raise ValueError("Selected goal receipt does not match the original source")
        return self._save(row, "RECORDED", receipt=receipt)

    def submit(self, request, projection_json, digest, files=None):
        row = self._record(request)
        if row.get("projectionJson") != projection_json or row["digest"] != digest or hashlib.sha256(projection_json.encode("utf-8")).hexdigest() != digest:
            raise ValueError("Confirm the exact visible preview digest")
        if row["state"] == "RECORDED":
            return row
        if row["state"] != "PREVIEWED":
            raise ValueError("Send is unconfirmed; query the original request, never resend")
        confirmed = json.loads(projection_json).get("attachments", [])
        files = [] if files is None else files
        if not isinstance(files, list) or len(files) != len(confirmed):
            raise ValueError("Select the exact attachments shown in the preview.")
        prepared = []
        for manifest, content in zip(confirmed, files):
            if not isinstance(content, str) or len(content) != 4 * ((manifest["size"] + 2) // 3):
                raise ValueError("A selected attachment changed. Preview it again.")
            decoded = base64.b64decode(content, validate=True)
            if len(decoded) != manifest["size"] or hashlib.sha256(decoded).hexdigest() != manifest["sha256"]:
                raise ValueError("A selected attachment changed. Preview it again.")
            prepared.append(decoded)
        payload = {"requestId": request, "projectionJson": projection_json, "digest": digest}
        send = self.platform.request
        identity = self._identity(send)
        for index, data in enumerate(prepared):
            for part, offset in enumerate(range(0, len(data), self.CHUNK_LIMIT)):
                result = send("/goal-proposals/" + request + "/attachment-chunks", {
                    "digest": digest, "file": index, "part": part,
                    "data": base64.b64encode(data[offset:offset + self.CHUNK_LIMIT]).decode("ascii")})
                if result != {"received": True}:
                    raise ValueError("Attachment upload is not confirmed. Retry the original preview.")
        # CAS commits before the one permitted POST, including concurrent button clicks.
        row = self._save(row, "SENDING", platformInstanceId=identity["platformInstanceId"])
        try:
            receipt = send("/goal-proposals", payload)
            return self._confirm(row, receipt)
        except (PlatformError, ValueError, KeyError, TypeError):
            return self._save(row, "UNKNOWN", note="Query the original request; no automatic replay")

    def query(self, request):
        row = self._record(request)
        if row["state"] == "PREVIEWED":
            raise ValueError("This selected projection has not been sent")
        send = self.platform.request
        identity = self._identity(send)
        if row.get("platformInstanceId") != identity["platformInstanceId"]:
            raise ValueError("Original platform instance changed; keep the original outcome unresolved")
        if row["state"] == "SENDING":
            row = self._save(row, "UNKNOWN", note="Interrupted send requires receipt lookup")
        try:
            receipt = send("/goal-proposals/" + request)
            return self._confirm(row, receipt)
        except (PlatformError, ValueError, KeyError, TypeError):
            # A 404 is not permission to POST again. It can be a different/stale source.
            if row["state"] == "RECORDED":
                return self._save(row, "RECORDED", note="Current lookup failed; retain the original verified receipt")
            return self._save(row, "UNKNOWN", note="Receipt not confirmed; only query this original request")

    def follow(self, request, action, body=None):
        row = self._record(request)
        if row["state"] != "RECORDED":
            raise ValueError("Verify the original receipt before following the wish")
        send = self.platform.request
        identity = self._identity(send)
        if row["platformInstanceId"] != identity["platformInstanceId"]:
            raise ValueError("Original platform instance changed")
        result = send("/goal-proposals/" + request + "/" + action, body)
        if not isinstance(result, dict) or result.get("goalId") != row["receipt"]["goalId"]:
            raise ValueError("Wish progress does not match the original receipt")
        return result
