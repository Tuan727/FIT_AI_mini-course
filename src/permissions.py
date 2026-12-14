from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

BLOCKED_NAMES = {".env", "config.local.json", "agent_memory.db"}


def resolve_safe_path(user_path: str) -> Path:
    raw = Path(user_path)
    target = (PROJECT_ROOT / raw).resolve() if not raw.is_absolute() else raw.resolve()

    if not target.is_relative_to(PROJECT_ROOT):
        raise PermissionError(f"Từ chối truy cập: '{user_path}' nằm ngoài thư mục dự án.")

    if target.name in BLOCKED_NAMES or any(part in BLOCKED_NAMES for part in target.parts):
        raise PermissionError(f"Từ chối truy cập: File '{target.name}' được bảo vệ.")

    return target