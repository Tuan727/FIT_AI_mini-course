import json
import os
from pathlib import Path
from dotenv import load_dotenv

CONFIG_DIR = Path(__file__).resolve().parent
ROOT_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = ROOT_DIR / ".env"

load_dotenv(dotenv_path=ENV_PATH)

API_KEY = os.getenv("OPENAI_API_KEY")
API_BASE_URL = os.getenv("OPENAI_BASE_URL")
MODEL_NAME = os.getenv("MODEL_NAME")

if not API_KEY or not API_BASE_URL or not MODEL_NAME:
    raise ValueError(
        "Thiếu cấu hình trong file .env. "
        "Hãy kiểm tra lại: API_KEY, API_BASE_URL, MODEL_NAME."
    )

DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "agent_memory.db"
WORKSPACE_DIR = ROOT_DIR
PROMPT_PATH = CONFIG_DIR / "helpdesk.md"

MAX_TOOL_ITERATIONS = 5          # Tối đa 5 vòng gọi tool / lượt
API_TIMEOUT_SECONDS = 30.0       # Timeout tối đa cho 1 request API
MAX_TURN_SECONDS = 60.0          # Tổng thời gian tối đa cho 1 lượt trả lời
MAX_TURN_TOKENS = 15000          # Đủ cho 3-4 bước LLM sau khi tối ưu nhánh động


def build_catalog_summary() -> str:
    stock_path = DATA_DIR / "stock.json"
    if not stock_path.exists():
        return "(Chưa có dữ liệu sản phẩm)"
    products = json.loads(stock_path.read_text(encoding="utf-8"))
    return "\n".join(
        f"- {p['id']}: {p['name']} ({', '.join(p.get('aliases', [])[:2])}) - {p['price_vnd']:,}đ - form {p['fit']}"
        for p in products
    )


CATALOG_SUMMARY = build_catalog_summary()
DEFAULT_SYSTEM_PROMPT = PROMPT_PATH.read_text(encoding="utf-8").replace(
    "{catalog_summary}", CATALOG_SUMMARY
)

# (Tùy chọn) Đơn giá USD / 1 triệu token để tính chi phí thực tế
PRICE_INPUT_PER_1M = 0.0
PRICE_OUTPUT_PER_1M = 0.0
MAX_TURN_COST_USD = 0.05         # Bỏ qua nếu đặt PRICE = 0.0


def build_system_prompt() -> str:
    template = PROMPT_PATH.read_text(encoding="utf-8")
    stock_path = DATA_DIR / "stock.json"

    if stock_path.exists():
        products = json.loads(stock_path.read_text(encoding="utf-8"))
        catalog_summary = "\n".join(
            f"- {p['id']}: {p['name']} ({', '.join(p.get('aliases', [])[:2])}) - {p['price_vnd']:,}đ - form {p['fit']}"
            for p in products
        )
    else:
        catalog_summary = "(Chưa có dữ liệu sản phẩm)"

    return template.replace("{catalog_summary}", catalog_summary)


DEFAULT_SYSTEM_PROMPT = build_system_prompt()