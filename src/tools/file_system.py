from src.permission import BLOCKED_NAMES, perm_manager


def read_file(file_path: str) -> str:
    try:
        target = perm_manager.check_path(file_path)
        if not target.exists():
            return f"Error: File '{file_path}' không tồn tại."
        if not target.is_file():
            return f"Error: '{file_path}' là thư mục, không phải file."
        return target.read_text(encoding="utf-8")
    except Exception as e:
        return f"Error: {e}"


def write_file(file_path: str, content: str) -> str:
    try:
        target = perm_manager.check_path(file_path, mode="write")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Đã ghi '{file_path}' ({len(content)} ký tự)."
    except Exception as e:
        return f"Error: {e}"


def list_files(dir_path: str = ".") -> str:
    try:
        target = perm_manager.check_path(dir_path)
        if not target.exists() or not target.is_dir():
            return f"Error: Thư mục '{dir_path}' không tồn tại."

        items = []
        for item in sorted(target.iterdir()):
            if item.name in BLOCKED_NAMES:
                continue
            tag = "[DIR] " if item.is_dir() else "[FILE]"
            items.append(f"{tag} {item.name}")
        return "\n".join(items) if items else "(Thư mục trống)"
    except Exception as e:
        return f"Error: {e}"