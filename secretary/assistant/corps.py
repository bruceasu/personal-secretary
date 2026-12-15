"""The user's decision admits one concrete Corps step, never an entire skill."""
from secretary.assistant.applications import manages
from secretary.assistant.tools import ConfirmationRequired, explicit_file_write
from secretary.models.corps import operation


class CorpsNotExecuted(ValueError):
    """Stopped before admitting an effect."""


def catalog(action, tools):
    applications = action.get("action") == "application_catalog"
    return {"items": operation("catalog", expected=tools.corps_location, name=action.get("name"),
                               applications=applications)["items"]}


def file_requested(tools):
    text = tools.request_text + "\n" + tools.user_message
    # Normalize intent words only. The original file path and proposed changes are untouched.
    for source, target in (("唔好", "不要"), ("唔使", "不用"), ("毋須", "不用"), ("別再", "别再"), ("唔想", "不要"),
                           ("檔案", "文件"), ("文檔", "文档"), ("報告", "报告"), ("報表", "报表"),
                           ("儲存", "保存"), ("寫", "写"), ("創建", "创建"), ("編輯", "编辑"),
                           ("修訂", "修订"), ("匯出", "导出"), ("輸出", "输出"), ("請", "请"),
                           ("點樣", "怎么"), ("怎樣", "怎么"), ("解釋", "解释"), ("說明", "说明")):
        text = text.replace(source, target)
    return explicit_file_write(text, tools.explicit_output_path)


def preview(action, trail, tools):
    daily_tools = {"read-file": "read_file", "list-files": "list_files", "web-fetch": "read_url",
                   "web-search": "search", "search-engine": "search"}
    application = manages(action.get("kind"), action.get("name"))
    if action.get("action") == "application_execute" and not application:
        raise CorpsNotExecuted("这项应用没有在秘书中登记，请使用 application_catalog 核对目录。")
    if action.get("action") == "corps_execute" and application and not trail:
        raise CorpsNotExecuted("这项应用由秘书管理，请使用 application_execute。")
    if action.get("kind") == "tool" and action.get("name") in daily_tools:
        raise CorpsNotExecuted(f"请使用秘书的 {daily_tools[action['name']]}。")
    try:
        reply = operation("preview", expected=tools.corps_location, target=action, trail=trail)
    except ValueError as error:
        raise CorpsNotExecuted(str(error)) from None
    if reply.get("rejected"):
        raise CorpsNotExecuted(reply["rejected"])
    if reply.get("complete") and trail:
        return {"status": "COMPLETED", "name": action["name"], "output": reply["output"],
                "completedSteps": len(trail)}
    step = reply.get("step")
    if not isinstance(step, dict) or step.get("ordinal") != len(trail) + 1:
        raise CorpsNotExecuted("Corps 没有返回可核对的下一步操作。")
    if step["kind"] == "model":
        message = "允许用当前模型处理下方这一次子任务？会计入本次模型用量。"
    elif step["kind"] == "tool" and step["name"] in {"write-file", "edit-file"}:
        if not file_requested(tools):
            raise CorpsNotExecuted("当前请求未明确要求写文件，未执行 Corps 写入。")
        if step["name"] == "edit-file" and step.get("backupBeforeEdit"):
            message = "允许这一次修改下方原件？Corps 会先保存原始字节的备份，并在结果中列出备份路径。请核对路径和替换内容。"
        else:
            message = "允许这一次直接写入下方文件？Corps 可能覆盖原件，不会自动生成备份。请先核对路径和完整内容。"
    elif step["kind"] in {"extension", "mcp", "tool"}:
        message = "允许这一次操作？它能以当前用户权限运行本机程序，可能更改文件或访问网络。请核对完整内容。"
    else:
        message = "允许 Corps 执行下方这一个步骤？本次批准不适用于后续步骤。"
    message += "结果会写入私人运行记录，并交给所选模型。"
    raise ConfirmationRequired(message, {**action, "step": step})


def admit(host, approved):
    runs, identity = host.runtime.runs, host.identity
    receipt = host.store.get("runtime", host.tools.tool_receipt)
    action = receipt["action"]
    trail = receipt.get("corpsSteps", [])
    step = approved.get("step")
    if (receipt.get("runId") != identity or receipt.get("state") != "STARTED"
            or not isinstance(step, dict) or step.get("ordinal") != len(trail) + 1
            or approved != {**action, "step": step}):
        raise CorpsNotExecuted("待执行步骤与本次批准不一致，未执行。")
    runs.check(identity)
    if step["kind"] == "model" and runs.get(identity)["modelCalls"] >= 11:
        raise CorpsNotExecuted("模型次数不足以继续子任务并核对结果，未请求模型。")
    written = None
    if step["kind"] == "tool" and step["name"] in {"read-file", "write-file", "edit-file", "list-files", "rg"}:
        path = step["arguments"].get("path")
        if path:
            try:
                resolved = host.tools.path({"action": step["name"], "path": path}, approved=True)
                if step["name"] in {"write-file", "edit-file"}:
                    written = {"path": str(resolved), "status": "UPDATED" if resolved.exists() else "CREATED"}
            except ValueError as error:
                raise CorpsNotExecuted(str(error)) from None
    runs.event(identity, "corps-step-start", tool=step["name"])
    reply = operation("execute", expected=host.tools.corps_location, target=action, trail=trail, approved=step)
    if reply.get("rejected"):
        raise CorpsNotExecuted(reply["rejected"])
    if step["kind"] == "model" and reply.get("model") is True:
        runs.check(identity)
        runs.count(identity, "modelCalls", 12)
        runs.event(identity, "model-start")
        output = host.runtime.model(step["arguments"]["prompt"])
        runs.event(identity, "model-end", status="completed", usageKnown=False)
    else:
        output = reply["output"]
    if written and step.get("backupBeforeEdit") and (edit := reply.get("fileEdit")) and edit.get("restorable"):
        operation_id = host.tools.files.record_corps_edit(written["path"], edit)
        written.update(operationId=operation_id, backupPath=edit["backupPath"], afterVersion=edit["afterVersion"])
    finished = {**step, "ok": True, "output": output}
    if written:
        finished.update(written)
        if written["path"] not in host.tools.written:
            host.tools.written.append(written["path"])
    if step["kind"] == "tool" and step["name"] == "web-fetch":
        host.tools.sources.append(step["arguments"]["url"])
    trail = [*trail, finished]
    runs.save(receipt, corpsSteps=trail)
    runs.event(identity, "corps-step-end", tool=step["name"], status="completed")
    nested = (action["kind"] == "skill" and not action["name"].startswith("skill:")
              or action["kind"] == "tool" and action["name"] in {"llm", "subagent"})
    if not nested:
        return {"status": "COMPLETED", "name": action["name"], "output": output,
                "completedSteps": len(trail), **(written or {})}
    try:
        return preview(action, trail, host.tools)
    except ConfirmationRequired:
        if runs.get(identity)["toolCalls"] >= 12:
            raise CorpsNotExecuted("工具次数已用完，已完成步骤保留在原记录中。") from None
        runs.count(identity, "toolCalls", 12)
        raise
