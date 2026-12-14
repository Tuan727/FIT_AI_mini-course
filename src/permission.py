from pathlib import Path
from src.config import DATA_DIR, WORKSPACE_DIR

BLOCKED_NAMES = {".env", ".git", ".venv", "__pycache__"}

READ_ONLY_PATHS = {
    (WORKSPACE_DIR / "src" / "permission.py").resolve(),
    (WORKSPACE_DIR / "src" / "config" / "__init__.py").resolve(),
    (WORKSPACE_DIR / "src" / "config" / "helpdesk.md").resolve(),
    (DATA_DIR / "stock.json").resolve(),
    (DATA_DIR / "size_chart.json").resolve(),
    (DATA_DIR / "promotions.json").resolve(),
    (DATA_DIR / "return_policy.json").resolve(),
}


class PermissionManager:
    def __init__(self, allowed_dirs: list[Path] | None = None) -> None:
        dirs = allowed_dirs or [WORKSPACE_DIR]
        self.allowed_dirs = [d.resolve() for d in dirs]

    def add_dir(self, dir_path: str | Path) -> None:
        self.allowed_dirs.append(Path(dir_path).resolve())

    def check_path(self, path_str: str, mode: str = "read") -> Path:
        raw_path = Path(path_str)
        target_path = (
            raw_path.resolve()
            if raw_path.is_absolute()
            else (self.allowed_dirs[0] / raw_path).resolve()
        )

        # 1. Chặn tuyệt đối tài nguyên nhạy cảm
        if any(part in BLOCKED_NAMES for part in target_path.parts):
            raise PermissionError(f"Bị chặn truy cập tài nguyên nhạy cảm: '{path_str}'")

        # 2. Chặn ngoài phạm vi thư mục cho phép
        if not any(target_path.is_relative_to(base) for base in self.allowed_dirs):
            raise PermissionError(f"Ngoài phạm vi cho phép: '{path_str}'")

        # 3. Chặn ghi vào các file lõi
        if mode == "write" and target_path in READ_ONLY_PATHS:
            raise PermissionError(f"Không được phép ghi vào file hệ thống: '{path_str}'")

        return target_path


perm_manager = PermissionManager()