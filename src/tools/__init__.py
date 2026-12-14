from typing import Any
from src.tools.file_system import FS_SCHEMA, FS_HANDLERS

TOOLS_SCHEMA = [
    *FS_SCHEMA,
]

TOOL_HANDLERS = {
    **FS_HANDLERS,
}


def run_tool(tool_name: str, tool_args: dict[str, Any]) -> str:
    func = TOOL_HANDLERS.get(tool_name)
    if not func:
        return f"Error: Tool '{tool_name}' không tồn tại."
    try:
        return str(func(**tool_args))
    except TypeError as e:
        return f"Error: Sai tham số cho '{tool_name}': {e}"
    except Exception as e:
        return f"Error khi chạy '{tool_name}': {e}"