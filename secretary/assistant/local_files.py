"""Load the file primitives from the Corps checkout selected for this runtime."""

from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location

from secretary.models.corps import location


def file_tools(expected=None):
    root, _, _ = location(expected)
    source = root / "src" / "corps_tools.py"
    if not source.is_file() or not source.resolve().is_relative_to(root):
        raise ValueError("所选 Corps 缺少共用文件工具，请更新同一项目。")
    return load(source)


@lru_cache(maxsize=4)
def load(source):
    spec = spec_from_file_location("_secretary_corps_tools", source)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
