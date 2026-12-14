import os
import json
from src.permissions import resolve_safe_path

def list_files(directory: str = ".") -> str:
    """Liệt kê tất cả file và thư mục con trong đường dẫn."""
    try:
        items = os.listdir(directory)
        return json.dumps({"directory": directory, "items": items}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)

def read_file(path: str) -> str:
    try:
        safe_path = resolve_safe_path(path)
        if not safe_path.is_file():
            return f"Lỗi: Không tìm thấy file '{path}'."
        return safe_path.read_text(encoding="utf-8")
    except PermissionError as e:
        return str(e)
    except Exception as e:
        return f"Lỗi đọc file: {e}"


def write_file(path: str, content: str) -> str:
    try:
        safe_path = resolve_safe_path(path)
        safe_path.parent.mkdir(parents=True, exist_ok=True)
        safe_path.write_text(content, encoding="utf-8")
    except PermissionError as e:
        return str(e)
    except Exception as e:
        return f"Lỗi ghi file: {e}"


TOOL_REGISTRY = {
    "list_files": list_files,
    "read_file": read_file,
    "write_file": write_file
}


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "Liệt kê các file và thư mục trong một đường dẫn.",
            "parameters": {
                "type": "object",
                "properties": {
                    "directory": {
                        "type": "string",
                        "description": "Đường dẫn thư mục (mặc định là '.' cho thư mục hiện tại)."
                    }
                },
                "required": ["directory"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Đọc nội dung của một file văn bản hoặc mã nguồn.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Đường dẫn tới file cần đọc (ví dụ: 'pyproject.toml')."
                    }
                },
                "required": ["file_path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Ghi nội dung vào một file văn bản hoặc mã nguồn.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Đường dẫn tới file cần ghi (ví dụ: 'output.txt')."
                    },
                    "content": {
                        "type": "string",
                        "description": "Nội dung cần ghi vào file."
                    }
                },
                "required": ["file_path", "content"]
            }
        }
    }
]