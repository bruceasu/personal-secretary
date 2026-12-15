---
name: generate-import-control-and-run
description: Generate an import control file for an existing CSV, then validate or run a single import. Use when the user needs both the control file and its import.
---

# Generate an Import Control File and Run It

1. Get the absolute CSV path and import date in `YYYY-MM-DD` format. If the user specifies an output file, use its absolute path too. Confirm the intended path or destination if it is ambiguous.
2. Call `import-control-file-generator` with the CSV path, date, and any requested output path, job, or database reference. Keep the actual control-file path from the receipt.
3. Pass that exact path to `import-tool` with `command=run-one`. Set `dryRun=true` for validation or planning. For a live import, confirm the destination and obtain approval for the concrete operation before using `dryRun=false`.
4. Report the control-file path and the outcome recorded by the import tool. If generation or validation fails, stop and report the error.

When the user only wants the control file, stop after generation. When the control file already exists, start with the import step. For multiple files, confirm the intended batch and destination separately.
