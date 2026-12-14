import re
from functools import lru_cache
from src.config import CATALOG_SUMMARY, PROMPT_PATH

_BRANCH_RE = re.compile(r"<!--\s*branch:\s*([a-zA-Z0-9_,\s-]+)\s*-->")


@lru_cache(maxsize=1)
def _load_sections() -> dict[str, str]:
    raw = PROMPT_PATH.read_text(encoding="utf-8")
    matches = list(_BRANCH_RE.finditer(raw))
    if not matches:
        return {"_full": raw}

    sections: dict[str, str] = {}
    preamble = raw[: matches[0].start()].strip()
    if preamble:
        sections["common"] = preamble

    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
        content = raw[start:end].strip()
        for key in (k.strip() for k in m.group(1).split(",")):
            sections[key] = f"{sections[key]}\n\n{content}" if key in sections else content

    return sections


def get_policy_prompt(intent: str | None) -> str:
    """Trả về phần tĩnh (common) ở đầu + đúng nhánh nghiệp vụ ở cuối, đã điền danh mục."""
    sections = _load_sections()
    if "_full" in sections:
        prompt = sections["_full"]
    else:
        common = sections.get("common", "")
        if intent and intent in sections:
            prompt = f"{common}\n\n{sections[intent]}".strip()
        else:
            # Khử trùng lặp khi một block dùng chung cho nhiều intent (vd: advise_size, check_stock)
            unique_branches = dict.fromkeys(v for k, v in sections.items() if k != "common")
            all_branches = "\n\n".join(unique_branches)
            prompt = f"{common}\n\n{all_branches}".strip()

    return prompt.replace("{catalog_summary}", CATALOG_SUMMARY)