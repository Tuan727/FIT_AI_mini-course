from pathlib import Path
from src.config import WORKSPACE_DIR

# Các file/thư mục nhạy cảm mặc định không cho agent chạm tới
BLOCKED_NAMES = {".env", ".git", ".venv", "__pycache__"}


class PermissionManager:
    def __init__(self, allowed_dirs: list[Path] | None = None) -> None:
        dirs = allowed_dirs or [WORKSPACE_DIR]
        self.allowed_dirs = [d.resolve() for d in dirs]

    def add_dir(self, dir_path: str | Path) -> None:
        """Mở rộng thêm thư mục được phép truy cập."""
        self.allowed_dirs.append(Path(dir_path).resolve())

    def check_path(self, path_str: str) -> Path:
        """Trả về Path hợp lệ nếu được phép truy cập, ngược lại ném PermissionError."""
        raw_path = Path(path_str)
        target_path = (
            raw_path.resolve()
            if raw_path.is_absolute()
            else (self.allowed_dirs[0] / raw_path).resolve()
        )

        # 1. Chặn file/thư mục nhạy cảm
        if any(part in BLOCKED_NAMES for part in target_path.parts):
            raise PermissionError(f"Bị chặn truy cập tài nguyên nhạy cảm: '{path_str}'")

        # 2. Kiểm tra có nằm trong danh sách thư mục được phép không
        if not any(target_path.is_relative_to(base) for base in self.allowed_dirs):
            raise PermissionError(f"Ngoài phạm vi cho phép: '{path_str}'")

        return target_path


# Instance mặc định dùng chung cho toàn dự án (mặc định chỉ trong root)
perm_manager = PermissionManager()