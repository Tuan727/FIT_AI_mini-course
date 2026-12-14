import json
import time
from typing import Any
from openai import APITimeoutError, OpenAI
import threading

from src.config import (
    API_BASE_URL,
    API_KEY,
    API_TIMEOUT_SECONDS,
    DEFAULT_SYSTEM_PROMPT,
    MAX_TOOL_ITERATIONS,
    MAX_TURN_COST_USD,
    MAX_TURN_SECONDS,
    MAX_TURN_TOKENS,
    MODEL_NAME,
    PRICE_INPUT_PER_1M,
    PRICE_OUTPUT_PER_1M,
)
from src.memory import MAX_HISTORY, MemoryManager
from src.tools import TOOLS_SCHEMA, run_tool


class Agent:
    def __init__(self, session_id: str = "default") -> None:
        self.session_id = session_id
        self.client = OpenAI(
            api_key=API_KEY,
            base_url=API_BASE_URL,
            timeout=API_TIMEOUT_SECONDS,
        )
        self.memory = MemoryManager()

    def _build_msgs(self) -> list[dict[str, Any]]:
        """Ghép system prompt, summary (nếu có) và lịch sử gần nhất."""
        state_data = self.memory.get_state(self.session_id)
        summary = state_data["summary"]

        sys_prompt = DEFAULT_SYSTEM_PROMPT
        if summary:
            sys_prompt += f"\n\n[Tóm tắt ngữ cảnh trước đó]:\n{summary}"

        history = self.memory.get_history(self.session_id, limit=MAX_HISTORY)

        # Tránh lỗi API nếu tin đầu tiên sau khi cắt bị mồ côi role='tool'
        while history and history[0]["role"] == "tool":
            history.pop(0)

        return [{"role": "system", "content": sys_prompt}, *history]

    def _compact_history(self, keep_last: int = 10) -> None:
        """Tóm tắt lịch sử khi vượt MAX_HISTORY rồi cắt bớt tin cũ."""
        if self.memory.count_history(self.session_id) <= MAX_HISTORY:
            return

        state_data = self.memory.get_state(self.session_id)
        old_summary = state_data["summary"]
        history = self.memory.get_history(self.session_id, limit=MAX_HISTORY + 10)

        to_summarize = history[:-keep_last] if len(history) > keep_last else history
        text_block = "\n".join(
            f"{m['role']}: {m.get('content') or '[tool_call]'}" for m in to_summarize
        )

        prompt = (
            "Hãy gộp bản tóm tắt cũ và đoạn hội thoại mới thành 1 bản tóm tắt ngắn gọn, "
            "giữ lại các thông tin, quyết định, mã đơn và số đo khách hàng quan trọng.\n\n"
            f"Tóm tắt cũ:\n{old_summary or '(Trống)'}\n\n"
            f"Hội thoại mới:\n{text_block}"
        )

        try:
            res = self.client.chat.completions.create(
                model=MODEL_NAME,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=400,
                timeout=15.0,
            )
            new_summary = (res.choices[0].message.content or "").strip()
            if new_summary:
                self.memory.save_state(self.session_id, summary=new_summary)
                self.memory.trim_history(self.session_id, keep_last=keep_last)
        except Exception:
            pass

    def _finish_with_fallback(self, fallback_msg: str) -> str:
        """Lưu câu fallback để giữ chuỗi message hợp lệ khi ngắt vòng lặp sớm."""
        self.memory.add_msg(self.session_id, role="assistant", content=fallback_msg)
        return fallback_msg

    def chat(self, user_input: str) -> str:
        self.memory.add_msg(self.session_id, role="user", content=user_input)

        start_time = time.monotonic()
        turn_tokens = 0
        turn_cost_usd = 0.0
        seen_calls: set[tuple[str, str]] = set()

        for _ in range(MAX_TOOL_ITERATIONS):
            # 1. Kiểm tra giới hạn thời gian trước khi gọi LLM
            remaining = MAX_TURN_SECONDS - (time.monotonic() - start_time)
            if remaining <= 0:
                return self._finish_with_fallback(
                    "Xin lỗi bạn, hệ thống xử lý hơi lâu nên mình tạm dừng để tránh bạn phải chờ. Bạn nhắn lại giúp mình nhé!"
                )

            msgs = self._build_msgs()
            try:
                res = self.client.chat.completions.create(
                    model=MODEL_NAME,
                    messages=msgs,
                    tools=TOOLS_SCHEMA,
                    max_tokens=800,
                    timeout=min(API_TIMEOUT_SECONDS, remaining),
                )
            except APITimeoutError:
                return self._finish_with_fallback(
                    "Xin lỗi bạn, kết nối tới hệ thống hiện bị chậm quá thời gian cho phép. Bạn thử gửi lại sau ít phút nhé!"
                )

            # 2. Cộng dồn token & chi phí của lượt hiện tại
            if res.usage:
                prompt_tk = res.usage.prompt_tokens or 0
                comp_tk = res.usage.completion_tokens or 0
                turn_tokens += res.usage.total_tokens or (prompt_tk + comp_tk)
                turn_cost_usd += (
                    prompt_tk * PRICE_INPUT_PER_1M + comp_tk * PRICE_OUTPUT_PER_1M
                ) / 1_000_000

            msg = res.choices[0].message
            tool_calls_data = (
                [tc.model_dump() for tc in msg.tool_calls] if msg.tool_calls else None
            )
            self.memory.add_msg(
                self.session_id,
                role="assistant",
                content=msg.content,
                tool_calls=tool_calls_data,
            )

            # 3. Điều kiện dừng tự nhiên: không gọi thêm tool
            if not msg.tool_calls:
                threading.Thread(target=self._compact_history, daemon=True).start()
                return msg.content or ""

            # 4. Thực thi tool (chỉ ghi log vào memory)
            for tc in msg.tool_calls:
                tool_name = tc.function.name
                try:
                    tool_args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    tool_args = {}

                # Bộ phát hiện lặp: kiểm tra cặp (tool_name, args chuẩn hóa)
                call_sig = (tool_name, json.dumps(tool_args, sort_keys=True, ensure_ascii=False))
                if call_sig in seen_calls:
                    return self._finish_with_fallback(
                        "Mình phát hiện hệ thống đang lặp lại thao tác tra cứu giống nhau nên tạm dừng. "
                        "Bạn cung cấp thêm thông tin cụ thể hơn giúp mình nhé!"
                    )
                seen_calls.add(call_sig)

                result = run_tool(tool_name, tool_args)
                self.memory.log_tool(self.session_id, tool_name, tool_args, result)

                self.memory.add_msg(
                    self.session_id,
                    role="tool",
                    content=result,
                    tool_call_id=tc.id,
                )

            # 5. Kiểm tra giới hạn ngân sách (token / chi phí) sau khi chạy tool
            if turn_tokens >= MAX_TURN_TOKENS or (
                MAX_TURN_COST_USD > 0 and turn_cost_usd >= MAX_TURN_COST_USD
            ):
                return self._finish_with_fallback(
                    "Yêu cầu này cần nhiều bước tra cứu vượt mức cho phép trong một lượt. Bạn tách nhỏ câu hỏi giúp mình để mình hỗ trợ chính xác hơn nhé!"
                )

        # 6. Chạm trần số vòng gọi tool
        return self._finish_with_fallback(
            "Xin lỗi bạn, mình chưa thể hoàn tất tra cứu sau nhiều bước thử. Bạn cung cấp thêm thông tin cụ thể hơn giúp mình nhé!"
        )