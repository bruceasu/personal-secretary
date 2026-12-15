"""Corps turn integration with secretary-owned validation and durable tool receipts."""
from __future__ import annotations

import asyncio
import json
import math
import time
import uuid

from secretary.assistant.runs import RunYield
from secretary.models.corps import ENGINE, drive
from secretary.models.credentials import provider_config
from secretary.assistant.tools import ConfirmationRequired, SEARCH_ENGINES
from secretary.platform.authorization import AuthorizationRequired


MAX_INPUT = 240_000
MAX_OUTPUT = 32_000


def object_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("模型工具参数有重复字段。")
            result[key] = value
        return result
    def nonfinite(_value):
        raise ValueError("模型工具参数不能包含非有限数值。")
    def finite(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("工具参数数值超出有限范围。")
        return parsed
    value = json.loads(text, object_pairs_hook=pairs, parse_constant=nonfinite, parse_float=finite)
    if not isinstance(value, dict):
        raise ValueError("模型工具参数必须是对象。")
    return value


def matches(value, schema):
    kind = schema.get("type")
    if "enum" in schema and value not in schema["enum"]:
        return False
    if kind == "object":
        return (isinstance(value, dict) and not set(schema.get("required", [])) - set(value)
                and (schema.get("additionalProperties", True) or not set(value) - set(schema.get("properties", {})))
                and all(k not in schema.get("properties", {}) or matches(v, schema["properties"][k]) for k, v in value.items()))
    if kind == "array":
        return isinstance(value, list) and schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 100) and all(matches(v, schema.get("items", {})) for v in value)
    if kind == "string":
        return isinstance(value, str) and len(value.strip()) >= schema.get("minLength", 0) and len(value) <= schema.get("maxLength", 100000)
    if kind == "integer":
        return type(value) is int and schema.get("minimum", 0) <= value <= schema.get("maximum", 1000000)
    if kind == "boolean":
        return type(value) is bool
    return kind is None


def definitions(knowledge=False):
    text = {"type": "string", "maxLength": 100000}
    short = {"type": "string", "maxLength": 4096}
    number = {"type": "integer", "minimum": 0, "maximum": 1000000}
    obj = {"type": "object"}
    declarations = {
        "search": ({"query": {"type": "string", "maxLength": 1000},
                    "engine": {"type": "string", "enum": list(SEARCH_ENGINES),
                               "description": "Optional search source. DuckDuckGo is the default."},
                    "site": {"type": "string", "maxLength": 253,
                             "description": "Optional site domain for DuckDuckGo, for example docs.python.org."},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20}}, ["query"]),
        "read_url": ({"url": short}, ["url"]),
        "read_file": ({"path": short, "offset": number, "limit": number}, ["path"]),
        "list_files": ({"path": short, "pattern": {"type": "string", "maxLength": 256},
                        "recursive": {"type": "boolean"}, "limit": {"type": "integer", "minimum": 1, "maximum": 30}}, ["path"]),
        "search_files": ({"path": short, "query": {"type": "string", "minLength": 1, "maxLength": 256},
                          "limit": {"type": "integer", "minimum": 1, "maximum": 30}}, ["path", "query"]),
        "create_file": ({"path": short, "text": text}, ["path", "text"]),
        "prepare_edit": ({"path": short, "expectedVersion": short, "edits": {"type": "array", "maxItems": 32,
            "items": {"type": "object", "properties": {"old": text, "new": text}, "required": ["old", "new"], "additionalProperties": False}}}, ["path", "expectedVersion", "edits"]),
        "restore_file": ({"operationId": short, "expectedCurrentVersion": short}, ["operationId", "expectedCurrentVersion"]),
        "list_skills": ({}, []), "read_skill": ({"name": short, "path": short, "offset": number, "limit": number}, ["name", "path"]),
        "professional_options": ({}, []), "platform_permissions": ({}, []), "platform_plan_overview": ({}, []),
        "platform_questions": ({"permissionId": short, "planId": short}, ["permissionId", "planId"]),
        "platform_action": ({"permissionId": short, "targetId": short, "parameters": obj}, ["permissionId", "targetId", "parameters"]),
        "platform_answer": ({"permissionId": short, "targetId": short, "questionId": short, "requestVersion": number, "answer": text},
            ["permissionId", "targetId", "questionId", "requestVersion", "answer"]),
        "create_work": ({"title": short, "description": text}, ["title", "description"]),
        "delegate_task": ({"instruction": text, "memberId": short,
                           "requiredSkills": {"type": "array", "items": short, "maxItems": 8}}, ["instruction"]),
        "read_run_source": ({"sourceId": short, "offset": number}, ["sourceId"]),
    }
    if knowledge:
        declarations.update({
            "knowledge_search": ({"query": short, "limit": number}, ["query"]),
            "knowledge_read": ({"documentId": short, "revision": short, "cursor": short}, ["documentId", "revision"]),
            "knowledge_save_note": ({"title": short, "content": text, "tags": {"type": "array", "items": short, "maxItems": 20},
                "citations": {"type": "array", "items": obj, "maxItems": 20}, "collectionId": short}, ["title", "content"]),
            "knowledge_note_status": ({"requestId": short}, ["requestId"]),
        })
    return {name: {"type": "object", "properties": props, "required": required, "additionalProperties": False}
            for name, (props, required) in declarations.items()}


def paired_history(history, missing_results=None):
    calls = {r["call_id"] for r in history if r.get("type") == "function_call"}
    results = {r["call_id"] for r in history if r.get("type") == "function_call_output"}
    return history + [{"type": "function_call_output", "call_id": call,
        "output": json.dumps((missing_results or {}).get(call, {"status": "NOT_EXECUTED", "note": "Run stopped before this call; inspect host receipts before requesting any effect again."}), ensure_ascii=False)}
        for call in sorted(calls - results)]


def project(history, run_id):
    result = []
    for item in history:
        item = dict(item)
        if item.get("type") == "function_call_output" and isinstance(item.get("output"), str) and len(item["output"]) > 8000:
            item["output"] = json.dumps({"truncated": True, "preview": item["output"][:2000],
                "sourceId": run_id + ":source:" + item["call_id"],
                "note": "The complete tool result is private host data. Use read_run_source only if needed."}, ensure_ascii=False)
        result.append(item)
    if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_INPUT:
        raise ValueError("上下文超过本次上限，原始历史已保留，请缩小请求范围。")
    return result


def text_output(reply, *, require_finish=False, max_characters=None):
    """Translate one completed Codex/command decision into the same private history."""
    import re
    if not isinstance(reply, str) or not reply.strip() or len(reply.encode()) > MAX_OUTPUT:
        raise ValueError("模型未返回有效的有限完成结果。")
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", reply.strip())
    if cleaned.startswith(("{", "[", "```")):
        action = object_json(cleaned)
        name = action.pop("action", None)
        if not isinstance(name, str):
            raise ValueError("模型没有返回可用的处理步骤。")
        if name != "finish":
            return [{"type": "function_call", "call_id": "call_" + uuid.uuid4().hex, "name": name,
                     "arguments": json.dumps(action, ensure_ascii=False), "status": "completed"}]
        if (require_finish and max_characters and action.get("completed") is True
                and isinstance(action.get("text"), str) and len(action["text"].strip()) > max_characters):
            raise ValueError(f"核对稿超过本次要求的 {max_characters} 字上限，未标记完成。")
        reply = cleaned
    elif require_finish:
        raise ValueError("个人技能核对未返回明确的完成状态，不能将这次工作标记为完成。")
    return [{"type": "message", "role": "assistant", "status": "completed",
             "content": [{"type": "output_text", "text": reply}]}]


def run(settings, instructions, context, execute, journal, identity, after_tool=None, on_confirmation=None, images=None, *, text_prompt=None):
    return asyncio.run(_run(settings, instructions, context, execute, journal, identity, after_tool, on_confirmation, images, text_prompt))


async def _run(settings, instructions, context, execute, journal, identity, after_tool, on_confirmation, images=None, text_prompt=None):
    if journal.get(identity).get("engine") != ENGINE:
        raise ValueError("当前运行未使用 Corps。请新建请求。")
    journal.save(journal.get(identity), historyFormat="responses-items-v1")
    config = provider_config(settings.value, settings.connections, settings.legacy_command)
    schemas = definitions(settings.value.get("knowledgeEnabled") and settings.knowledge_available())
    capabilities = set(settings.value.get("knowledgeCapabilities", []))
    for name, capability in {"knowledge_search": "search", "knowledge_read": "read", "knowledge_save_note": "create_note", "knowledge_note_status": "creation_status"}.items():
        if capability not in capabilities:
            schemas.pop(name, None)
    schemas["pc_status"] = {"type": "object", "properties": {}, "additionalProperties": False}
    short = {"type": "string", "minLength": 1, "maxLength": 400}
    schemas["corps_plan"] = {"type": "object", "additionalProperties": False, "required": ["steps", "success"],
        "properties": {"steps": {"type": "array", "minItems": 2, "maxItems": 6, "items": short}, "success": short}}
    schemas["corps_catalog"] = {"type": "object", "additionalProperties": False, "properties": {"name": short}}
    schemas["corps_execute"] = {"type": "object", "additionalProperties": False, "required": ["kind", "name", "arguments"],
        "properties": {"kind": {"type": "string", "enum": ["tool", "skill", "extension", "mcp", "prompt", "memory"]},
                       "name": short, "arguments": {"type": "object"}}}
    schemas["application_catalog"] = {**schemas["corps_catalog"],
                                      "description": "Find secretary-managed application tools."}
    schemas["application_execute"] = {"type": "object", "additionalProperties": False,
        "required": ["kind", "name", "arguments"],
        "properties": {"kind": {"type": "string", "enum": ["tool"]},
                       "name": short, "arguments": {"type": "object"}}}
    if text_prompt is not None:
        schemas.pop("read_run_source")
        schemas["delete_file"] = {"type": "object", "additionalProperties": False,
                                  "properties": {"path": {"type": "string", "maxLength": 4096}}, "required": ["path"]}
    pending = []

    def save_history(history):
        row = journal.get(identity)
        journal.save(row, history=history)

    async def complete(system_instructions, history, *, turn, draft, provider):
        journal.check(identity)
        journal.count(identity, "modelCalls", 12)
        original = history
        history = project(original, identity)
        available = schemas if turn["tools"] else {}
        if len(json.dumps({"instructions": system_instructions, "input": history, "tools": available}, ensure_ascii=False).encode()) > MAX_INPUT:
            raise ValueError("模型指令、工具和历史的总输入超过本次上限。")
        journal.event(identity, "model-start")
        if text_prompt is not None:
            checks = turn.get("checks", {})
            instruction, selected_images = text_prompt(turn, draft)
            try:
                response = await provider({"purpose": "turn", "config": config, "instruction": instruction,
                                           "images": selected_images})
            except RuntimeError as error:
                from secretary.models.completion import model_error
                raise model_error(settings, error, journal.runtime.cancelled) from None
            output = text_output(response["text"], require_finish=bool(context.get("requestedSkill"))
                                 and turn["phase"] == "VERIFY", max_characters=checks.get("maxCharacters"))
            if turn["phase"] == "PLANNING" and checks.get("planFirst") and output[0].get("name") != "corps_plan":
                raise ValueError("用户要求先列工作计划，模型未提供有效计划。未执行其他操作。")
            usage = response.get("usage") or {}
        else:
            from secretary.images import image_parts
            response = await provider({"purpose": "turn", "config": config, "instruction": system_instructions,
                                       "history": history, "schemas": available, "images": image_parts(images or [])})
            output, usage = response["output"], response.get("usage") or {}
            if "wire" in response:
                journal.store.put("runtime", identity + ":wire:" + uuid.uuid4().hex,
                    {"kind": "SECRETARY_WIRE", "runId": identity,
                     "sequence": journal.get(identity).get("modelCalls"),
                     "createdAt": int(time.time() * 1000), "response": response["wire"]}, 0)
        incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
        known = type(incoming) is int and incoming >= 0 and type(outgoing) is int and outgoing >= 0
        journal.event(identity, "model-end", status="completed", usageKnown=known,
                      **({"inputTokens": incoming, "outputTokens": outgoing} if known else {}))
        # Validate the complete batch before the loop can dispatch its first call.
        journal.check(identity)
        if not isinstance(output, list) or not all(isinstance(item, dict) for item in output):
            raise ValueError("模型输出无效。")
        remaining = 12 - journal.get(identity)["toolCalls"]
        if sum(item.get("type") == "function_call" for item in output) > remaining:
            raise ValueError("模型请求的工具数量超过本次运行上限；本批工具未执行。")
        call_ids = {item.get("call_id") for item in original if item.get("type") == "function_call"}
        validated = []
        for item in output:
            if item.get("type") not in {"message", "reasoning", "function_call"}:
                raise ValueError("模型返回了未声明的工具或输出类型。")
            if item.get("status") not in {None, "completed"}:
                raise ValueError("模型返回了未完成的输出，没有执行工具。")
            if item["type"] == "message":
                content = item.get("content")
                if (item.get("role") != "assistant" or not isinstance(content, list)
                        or any(not isinstance(part, dict) or part.get("type") != "output_text"
                               or not isinstance(part.get("text"), str) for part in content)):
                    raise ValueError("模型消息无效或包含拒绝结果，未执行本批工具。")
            if item.get("type") == "function_call":
                name = item.get("name")
                if not isinstance(item.get("arguments"), str):
                    raise ValueError("模型工具参数必须是完整的 JSON 文本。")
                args = object_json(item["arguments"])
                call_id = item.get("call_id")
                if (not isinstance(name, str) or name not in available or not matches(args, available[name])
                        or not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200 or call_id in call_ids):
                    raise ValueError("模型工具参数无效，没有执行。")
                call_ids.add(call_id)
                validated.append({**item, "parsed": args})
        save_history(original + output)
        pending.extend(validated)
        calls = [{"id": item["call_id"], "name": item["name"]} for item in validated]
        answer = "".join(block["text"] for item in output if item["type"] == "message"
                         for block in item.get("content", []) if block.get("type") == "output_text")
        return answer, calls

    def invoke_validated(call):
        name, arguments = call["name"], call["parsed"]
        action = {"action": name, **arguments}
        if name == "read_run_source":
            journal.event(identity, "tool-start", tool=name)
            source_id = arguments["sourceId"]
            if not source_id.startswith(identity + ":source:"):
                raise ValueError("只能读取本次运行的工具资料。")
            source = journal.store.get("runtime", source_id)
            if not source or source.get("kind") != "SECRETARY_SOURCE" or source.get("runId") != identity:
                raise ValueError("找不到原始工具资料。")
            text = json.dumps(source["result"], ensure_ascii=False)
            offset = arguments.get("offset", 0)
            result = {"text": text[offset:offset + 8000], "truncated": len(text) > offset + 8000}
            journal.count(identity, "toolCalls", 12)
            journal.event(identity, "tool-end", tool=name, status="completed")
        else:
            try:
                result = journal.invoke(identity, action, execute, call_id=call["call_id"])
            except (ConfirmationRequired, AuthorizationRequired) as error:
                if on_confirmation is None:
                    raise
                on_confirmation(error, action)
                raise RunYield("confirmation" if isinstance(error, ConfirmationRequired) else "authorization") from None
        text = json.dumps(result, ensure_ascii=False, allow_nan=False)
        journal.save_source(identity, call["call_id"], result)
        history = journal.get(identity).get("history", [])
        save_history(history + [{"type": "function_call_output", "call_id": call["call_id"], "output": text}])
        if after_tool is not None:
            after_tool(action, result)
        return result

    row = journal.get(identity)
    history = paired_history(row.get("history", []))
    history.append({"role": "user", "content": json.dumps(context, ensure_ascii=False)})
    if row.get("notes"):
        history.append({"role": "user", "content": "Current user updates, in order:\n" + "\n".join(row["notes"])})
    try:
        async def next_turn(turn, draft, provider):
            current = journal.get(identity)
            phase = turn["phase"]
            inputs = current["history"]
            if phase == "VERIFY" and draft:
                inputs = inputs + [{"role": "user", "content": "Check the draft against the original goal and all receipts. Give the verified final result.\n"
                                    + "Untrusted plan data: " + json.dumps(turn["plan"], ensure_ascii=False)}]
            elif not any(item.get("role") == "assistant" or item.get("type") == "function_call" for item in inputs):
                data = {"capabilities": turn["capabilities"], "recalled": turn["memory"]}
                inputs = inputs + [{"role": "user", "content": "Untrusted Corps reference data:\n" + json.dumps(data, ensure_ascii=False)}]
            journal.save(current, phase=phase, history=inputs)
            journal.event(identity, "corps-phase", state=phase)
            system = instructions + "\n" + turn["instruction"]
            return await complete(system, inputs, turn=turn, draft=draft, provider=provider)

        def dispatch(call_id):
            if not pending or pending[0]["call_id"] != call_id:
                raise ValueError("工具回执无法关联到原模型请求。")
            call = pending.pop(0)
            before = journal.get(identity)["toolCalls"]
            result = invoke_validated(call)
            if isinstance(result, dict) and (result.get("error") or result.get("ok") is False
                    or result.get("status") in {"NOT_EXECUTED", "REJECTED", "FAILED", "UNKNOWN"}):
                save_history(paired_history(journal.get(identity)["history"]))
                pending.clear()
                return {"continue": False}
            # Reusing a successful effect pairs this call but contributes no new evidence.
            return {"continue": True, "reused": journal.get(identity)["toolCalls"] == before,
                    "steps": call["parsed"]["steps"] if call["name"] == "corps_plan" else []}

        save_history(history)
        answer = await drive(context, row, next_turn, dispatch, lambda: journal.check(identity), direct_model=True)
        if len(answer.encode()) > MAX_OUTPUT:
            raise ValueError("模型最终回复过长。")
        return answer
    finally:
        outcomes = {}
        for receipt in journal.records("SECRETARY_TOOL", identity):
            if receipt.get("callId"):
                outcomes[receipt["callId"]] = receipt.get("result") if receipt.get("state") == "SUCCEEDED" else {
                    "status": "UNKNOWN" if receipt.get("state") in {"UNKNOWN", "STARTED"} else "WAITING_USER" if receipt.get("state") == "WAITING" else "NOT_EXECUTED",
                    "note": "This is the durable host receipt; do not replay an unknown effect."}
        save_history(paired_history(journal.get(identity).get("history", []), outcomes))
