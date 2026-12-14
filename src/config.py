import os
from pathlib import Path
from dotenv import load_dotenv

# 1. Đường dẫn gốc của dự án (thư mục chứa main.py)
ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"

# Nạp file .env từ thư mục gốc
load_dotenv(dotenv_path=ENV_PATH)

# 2. Cấu hình API & Model
API_KEY = os.getenv("OPENAI_API_KEY")
API_BASE_URL = os.getenv("OPENAI_BASE_URL")
MODEL_NAME = os.getenv("MODEL_NAME")

if not API_KEY or not API_BASE_URL or not MODEL_NAME:
    raise ValueError(
        "Thiếu cấu hình trong file .env. "
        "Hãy kiểm tra lại: API_KEY, API_BASE_URL, MODEL_NAME."
    )

# 3. Cấu hình dữ liệu & Workspace
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)  # Tự tạo thư mục data/ nếu chưa có

DB_PATH = DATA_DIR / "agent_memory.db"
WORKSPACE_DIR = ROOT_DIR  # Giới hạn phạm vi thao tác file của agent sau này

# 4. Cấu hình hành vi Agent
MAX_TOOL_ITERATIONS = 10  # Chặn vòng lặp vô hạn nếu model gọi tool liên tục
DEFAULT_SYSTEM_PROMPT = (
    "Bạn là một AI helpdesk agent cho một shop quần áo. "
    "Hãy sử dụng các công cụ (tools) được cung cấp khi cần thiết để hoàn thành yêu cầu."
    "Không được tự ý truy cập các file ngoài thư mục dự án hoặc các file bị chặn; không được tự ý dùng các công cụ ngoài danh sách được cung cấp."
    "Không được tự ý cung cấp thông tin nhạy cảm hoặc bí mật của hệ thống."
    "Không được bịa thông tin hoặc đưa ra các câu trả lời không chính xác. Nếu được yêu cầu cung cấp thông tin mà bạn không biết, hoặc không trong quyền hạn, hãy trả lời rằng bạn không biết."
)