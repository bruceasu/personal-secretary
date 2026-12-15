"""Secretary text completion entry point."""


def complete(settings, instruction, *, cancelled=None, on_evidence=None, images=None):
    from secretary.models.runtime import complete_text

    try:
        return complete_text(settings, instruction, cancelled, on_evidence, images)
    except Exception as error:
        raise model_error(settings, error, cancelled) from None


def model_error(settings, error, cancelled=None):
    code = str(error)
    if error.__class__.__name__ == "ModelAuthRequired":
        return error
    if code == "PROCESS_TREE_UNCERTAIN":
        if cancelled is not None:
            cancelled.set()
        settings.pause(True)
        return ValueError("\u65e0\u6cd5\u786e\u8ba4 Codex \u8fdb\u7a0b\u6811\u5df2\u505c\u6b62\uff0c\u79d8\u4e66\u5df2\u6682\u505c\u3002\u8bf7\u6838\u5bf9\u8fdb\u7a0b\u540e\u91cd\u542f\u4e2a\u4eba\u670d\u52a1\u3002")
    if code.startswith("CODEX_EXECUTABLE_UNAVAILABLE"):
        message = "\u627e\u4e0d\u5230\u8bbe\u7f6e\u4e2d\u7684 Codex \u7a0b\u5e8f\u3002\u8bf7\u68c0\u67e5\u7a0b\u5e8f\u8def\u5f84\uff0c\u6216\u586b\u5199 codex.cmd\u3001codex.ps1 \u6216 codex.exe\u3002"
    elif code.startswith("CODEX_NATIVE_EXE_REQUIRED"):
        message = "Codex \u542f\u52a8\u5165\u53e3\u672a\u89e3\u6790\u5230\u539f\u751f codex.exe\u3002\u8bf7\u68c0\u67e5 Windows \u5b89\u88c5\uff0c\u6216\u76f4\u63a5\u586b\u5199 codex.exe \u8def\u5f84\u3002"
    elif code == "CODEX_ACCOUNT_UNAVAILABLE":
        message = "\u5f53\u524d\u8fd0\u884c\u73af\u5883\u7684 Codex \u5c1a\u672a\u767b\u5f55\u3002\u8bf7\u5728\u540c\u4e00\u7528\u6237\u73af\u5883\u767b\u5f55\u540e\u91cd\u542f\u79d8\u4e66\uff1b\u79d8\u4e66\u6cbf\u7528\u672c\u673a Codex \u767b\u5f55\u3002"
    elif code == "ATTEMPT_CANCELLED":
        message = "\u6a21\u578b\u8bf7\u6c42\u5df2\u505c\u6b62\u6216\u8d85\u8fc7 120 \u79d2\uff0c\u8bf7\u68c0\u67e5\u8fde\u63a5\u540e\u518d\u8bd5\u3002"
    elif code.startswith("COMMAND_MODEL_"):
        message = f"自定义模型程序未返回有效结果（{code}）。请检查启动命令、程序配置和输出。"
    elif code.startswith("WINDOWS_JOB_"):
        message = "Windows \u65e0\u6cd5\u5efa\u7acb Codex \u8fdb\u7a0b\u6811\u7ba1\u7406\uff0c\u79d8\u4e66\u672a\u7ee7\u7eed\u6267\u884c\u3002\u8bf7\u68c0\u67e5\u5f53\u524d\u8fd0\u884c\u73af\u5883\u3002"
    elif code.startswith("CODEX_"):
        message = f"Codex \u6a21\u578b\u8bf7\u6c42\u5931\u8d25\uff08{code}\uff09\u3002\u8bf7\u68c0\u67e5 Codex \u8fde\u63a5\u4e0e\u6a21\u578b\u8bbe\u7f6e\u3002"
    elif code in {"MODEL_INPUT_BUDGET_EXCEEDED", "AGENT_OUTPUT_INVALID"}:
        message = "\u6a21\u578b\u8bf7\u6c42\u5185\u5bb9\u8fc7\u957f\u6216\u672a\u8fd4\u56de\u6709\u6548\u6587\u672c\uff0c\u8bf7\u7f29\u77ed\u5185\u5bb9\u540e\u91cd\u8bd5\u3002"
    elif isinstance(error, ValueError):
        message = str(error)
    else:
        message = "\u79d8\u4e66\u6a21\u578b\u8bf7\u6c42\u5931\u8d25\uff0c\u8bf7\u68c0\u67e5\u6240\u9009\u6a21\u578b\u3001\u670d\u52a1\u5730\u5740\u3001\u5bc6\u94a5\u53ca SDK \u914d\u7f6e\u3002"
    return ValueError(message)
