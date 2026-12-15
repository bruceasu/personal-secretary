"""Application catalog owned by the secretary and executed through Corps."""

from pathlib import Path

APPLICATION_TOOLS_DIR = Path(__file__).resolve().parents[2] / "tools"

APPLICATION_TOOLS = (
    "format-converter", "import-control-file-generator", "import-tool",
    "mysql-client", "pgsql-client", "sql-schema-loader", "youtube-transcript",
)


def manages(kind, name):
    return kind == "tool" and name in APPLICATION_TOOLS
