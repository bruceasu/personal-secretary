---
name: playwright-ui-smoke-test
description: Open a page with Playwright, inspect a snapshot, and report whether expected content or behavior is present. Use for a quick browser-based UI smoke test.
compatibility: Requires the playwright-cli tool and browser access to the target page.
---

# Playwright UI Smoke Test

1. Get the target URL and any expected text or behavior. Choose a fresh `session` name for the task unless the user requests an existing session.
2. Open the page with `playwright-cli`. After its result arrives, take a snapshot in the same session. Take a screenshot for visual evidence, using the requested path if the user supplied one.
3. Check the snapshot against the expected behavior. Report pass, warning, or fail, what was checked, any evidence gaps, and useful next actions. Include the screenshot path only if the tool returned one.
4. Close a session opened for this task when it is no longer needed. Leave a pre-existing session under the user's control.

Use the existing tool approval for each browser action. A screenshot or an open tab alone does not prove that the expected behavior passed. Save a report only when the user asks for one.
