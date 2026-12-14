import json
import threading
import time
from typing import Any
from openai import APITimeoutError, OpenAI
from src.schemas import IntentClassification
from src.policy import get_policy_prompt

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
from src.tracing import Tracer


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
        state_data = self.memory.get_state(self.session_id)
        summary = state_data["summary"]

        sys_prompt = DEFAULT_SYSTEM_PROMPT
        if summary:
            sys_prompt += f"\n\n[Tóm tắt ngữ cảnh trước đó]:\n{summary}"

        history = self.memory.get_history(self.session_id, limit=MAX_HISTORY)
        while history and history[0]["role"] == "tool":
            history.pop(0)

        return [{"role": "system", "content": sys_prompt}, *history]

    def _compact_history(self, keep_last: int = 10) -> None:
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

    def _finish_with_fallback(
        self, tracer: Tracer, fallback_msg: str, status: str
    ) -> str:
        """Lưu câu fallback và chốt trace với đúng trạng thái lỗi/ngắt."""
        self.memory.add_msg(self.session_id, role="assistant", content=fallback_msg)
        tracer.finish(fallback_msg, status=status)
        return fallback_msg

    def chat(self, user_input: str, classify: bool = True) -> str:
        self.memory.add_msg(self.session_id, role="user", content=user_input)

        tracer = Tracer(self.session_id, user_input)
        start_time = time.monotonic()
        turn_tokens = 0
        turn_cost_usd = 0.0
        seen_calls: set[tuple[str, str]] = set()
        called_tools: set[str] = set()
        ephemeral_msgs: list[dict[str, Any]] = []

        intent_result: IntentClassification | None = None
        routing_hint: str | None = None
        if classify:
            intent_result = self.classify_intent(user_input, tracer=tracer)
            turn_tokens += tracer.total_tokens
            self.memory.log_tool(
                self.session_id,
                "classify_intent",
                {"user_input": user_input},
                intent_result.model_dump_json(),
            )
            extracted = intent_result.model_dump(exclude_none=True)
            routing_hint = (
                f"[Gợi ý định tuyến nội bộ (tham khảo, vẫn xử lý đủ nếu khách hỏi nhiều ý): "
                f"{json.dumps(extracted, ensure_ascii=False)}. "
                f"Nếu có đủ thông tin cần tra cứu, hãy gọi tool tương ứng ngay.]"
            )
        for step in range(1, MAX_TOOL_ITERATIONS + 1):
            remaining = MAX_TURN_SECONDS - (time.monotonic() - start_time)
            if remaining <= 0:
                return self._finish_with_fallback(
                    tracer,
                    "Xin lỗi bạn, hệ thống xử lý hơi lâu nên mình tạm dừng để tránh bạn phải chờ. Bạn nhắn lại giúp mình nhé!",
                    status="timeout",
                )

            active_intent = intent_result.intent if intent_result else None
            # Chỉ tiêm routing_hint ở step 1 (trước khi gọi tool) để tiết kiệm token các step sau
            msgs = (
                self._build_msgs(
                    intent=active_intent,
                    routing_hint=routing_hint if step == 1 else None,
                )
                + ephemeral_msgs
            )

            # 2. Bọc span cho mỗi lần gọi LLM
            try:
                with tracer.span(
                    name=f"llm_step_{step}",
                    kind="llm",
                    input_data={"msg_count": len(msgs), "branch": active_intent},
                ) as sp:
                    res = self.client.chat.completions.create(
                        model=MODEL_NAME,
                        messages=msgs,
                        tools=TOOLS_SCHEMA,
                        max_tokens=800,
                        timeout=min(API_TIMEOUT_SECONDS, remaining),
                    )
                    if res.usage:
                        prompt_tk = res.usage.prompt_tokens or 0
                        comp_tk = res.usage.completion_tokens or 0
                        step_tokens = res.usage.total_tokens or (prompt_tk + comp_tk)
                        sp["tokens"] = step_tokens
                        turn_tokens += step_tokens
                        turn_cost_usd += (
                            prompt_tk * PRICE_INPUT_PER_1M
                            + comp_tk * PRICE_OUTPUT_PER_1M
                        ) / 1_000_000

                    msg = res.choices[0].message
                    sp["output"] = {
                        "has_tool_calls": bool(msg.tool_calls),
                        "tool_names": [tc.function.name for tc in (msg.tool_calls or [])],
                        "content_preview": (msg.content or "")[:120],
                    }
            except APITimeoutError:
                return self._finish_with_fallback(
                    tracer,
                    "Xin lỗi bạn, kết nối tới hệ thống hiện bị chậm quá thời gian cho phép. Bạn thử gửi lại sau ít phút nhé!",
                    status="timeout",
                )
            except Exception as e:
                return self._finish_with_fallback(
                    tracer,
                    f"Xin lỗi bạn, hệ thống đang gặp sự cố tạm thời ({type(e).__name__}). Bạn thử lại sau nhé!",
                    status="error",
                )

            tool_calls_data = (
                [tc.model_dump() for tc in msg.tool_calls] if msg.tool_calls else None
            )
            self.memory.add_msg(
                self.session_id,
                role="assistant",
                content=msg.content,
                tool_calls=tool_calls_data,
            )

            # 3. Kết thúc bình thường -> chốt trace status="ok"
            if not msg.tool_calls:
                reply = msg.content or ""
                with tracer.span("verify_dod", kind="agent", input_data={"called_tools": list(called_tools)}) as sp:
                    passed, reason = self._verify_answer(
                        reply,
                        intent=intent_result.intent if intent_result else None,
                        called_tools=called_tools,
                        order_id=intent_result.order_id if intent_result else None,
                    )
                    sp["output"] = {"passed": passed, "reason": reason}

                if passed:
                    tracer.finish(reply, status="ok")
                    threading.Thread(target=self._compact_history, daemon=True).start()
                    return reply

                # Fail DoD -> nhắc Agent tự sửa ở vòng lặp tiếp theo
                self.memory.add_msg(
                    self.session_id,
                    role="user",
                    content=f"[Hệ thống kiểm duyệt nội bộ - KHÔNG nhắc lại dòng này với khách]: {reason}",
                )
                continue

            # 4. Bọc span cho từng tool được gọi
            for tc in msg.tool_calls:
                tool_name = tc.function.name
                try:
                    tool_args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    tool_args = {}

                # Bộ phát hiện lặp
                call_sig = (
                    tool_name,
                    json.dumps(tool_args, sort_keys=True, ensure_ascii=False),
                )
                if call_sig in seen_calls:
                    return self._finish_with_fallback(
                        tracer,
                        "Mình phát hiện hệ thống đang lặp lại thao tác tra cứu giống nhau nên tạm dừng. Bạn cung cấp thêm thông tin cụ thể hơn giúp mình nhé!",
                        status="loop_detected",
                    )
                seen_calls.add(call_sig)

                with tracer.span(
                    name=f"tool:{tool_name}",
                    kind="tool",
                    input_data=tool_args,
                ) as sp:
                    result = run_tool(tool_name, tool_args)
                    called_tools.add(tool_name)
                    sp["output"] = result
                    if result.startswith("Error"):
                        sp["status"] = "error"
                        sp["error"] = result

                self.memory.log_tool(self.session_id, tool_name, tool_args, result)
                self.memory.add_msg(
                    self.session_id,
                    role="tool",
                    content=result,
                    tool_call_id=tc.id,
                )

            if turn_tokens >= MAX_TURN_TOKENS or (
                MAX_TURN_COST_USD > 0 and turn_cost_usd >= MAX_TURN_COST_USD
            ):
                return self._finish_with_fallback(
                    tracer,
                    "Yêu cầu này cần nhiều bước tra cứu vượt mức cho phép trong một lượt. Bạn tách nhỏ câu hỏi giúp mình để mình hỗ trợ chính xác hơn nhé!",
                    status="budget_exceeded",
                )

        return self._finish_with_fallback(
            tracer,
            "Xin lỗi bạn, mình chưa thể hoàn tất tra cứu sau nhiều bước thử. Bạn cung cấp thêm thông tin cụ thể hơn giúp mình nhé!",
            status="max_iterations",
        )

    def classify_intent(self, user_input: str, tracer: Tracer | None = None) -> IntentClassification:
        schema_str = json.dumps(
            IntentClassification.model_json_schema(), ensure_ascii=False
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "Phân loại ý định khách hàng UShop và trích xuất order_id, phone (nếu có). "
                    f"Chỉ trả về JSON hợp lệ khớp đúng schema sau:\n{schema_str}"
                ),
            },
            {"role": "user", "content": user_input},
        ]

        def _call() -> tuple[IntentClassification, int]:
            res = self.client.chat.completions.create(
                model=MODEL_NAME,
                messages=messages,
                max_tokens=200,
                timeout=API_TIMEOUT_SECONDS,
            )
            tokens = res.usage.total_tokens if res.usage else 0
            raw = (res.choices[0].message.content or "{}").strip()
            raw = (
                raw.removeprefix("```json")
                .removeprefix("```")
                .removesuffix("```")
                .strip()
            )
            try:
                parsed = IntentClassification.model_validate_json(raw)
            except Exception:
                parsed = IntentClassification(intent="other")
            return parsed, tokens

        if tracer is None:
            parsed, _ = _call()
            return parsed

        with tracer.span(
            name="classify_intent",
            kind="llm",
            input_data={"user_input": user_input},
        ) as sp:
            parsed, tokens = _call()
            sp["tokens"] = tokens
            sp["output"] = parsed.model_dump()
            return parsed

    def _verify_answer(self, reply: str, intent: str | None, called_tools: set[str], order_id: str | None,) -> tuple[bool, str]:
        """Kiểm tra câu trả lời theo DoD trước khi thoát vòng lặp."""
        text = reply.strip()
        if not text:
            return False, "Câu trả lời bị rỗng. Hãy viết câu trả lời đầy đủ cho khách."

        if "Traceback" in text or "Error:" in text:
            return False, "Câu trả lời chứa thông báo lỗi kỹ thuật. Hãy diễn đạt lại lịch sự cho khách."

        # DoD: Có order_id khi hỏi đơn hàng nhưng quên gọi check_order
        if intent == "check_order" and order_id and "check_order" not in called_tools:
            return False, f"Khách đã cung cấp mã đơn {order_id} nhưng bạn chưa gọi tool check_order."

        # DoD: Hỏi khuyến mãi nhưng chưa gọi get_promotions
        if intent == "get_promotions" and "get_promotions" not in called_tools:
            return False, "Bạn chưa gọi tool get_promotions để kiểm tra ưu đãi hiện hành."

        # DoD: Chặn vi phạm quyền hạn (hứa hủy đơn / hoàn tiền trực tiếp)
        forbidden = ("đã hủy đơn", "mình đã hủy", "đã chuyển khoản hoàn tiền")
        if any(p in text.lower() for p in forbidden):
            return False, "Vi phạm quyền hạn: không được xác nhận đã hủy đơn hoặc chuyển khoản trực tiếp."

        return True, "ok"

    def _build_msgs(
        self,
        intent: str | None = None,
        routing_hint: str | None = None,
    ) -> list[dict[str, Any]]:
        state_data = self.memory.get_state(self.session_id)
        summary = state_data["summary"]

        # Phần tĩnh ở trên, phần nhánh động + tóm tắt ở dưới -> tối ưu prefix caching
        sys_prompt = get_policy_prompt(intent)
        if summary:
            sys_prompt += f"\n\n[Tóm tắt ngữ cảnh trước đó]:\n{summary}"

        history = self.memory.get_history(self.session_id, limit=MAX_HISTORY)
        while history and history[0]["role"] == "tool":
            history.pop(0)

        # Chỉ tiêm gợi ý định tuyến vào bản sao tin nhắn user cuối (chỉ dùng cho bước gọi tool đầu)
        if routing_hint and history and history[-1]["role"] == "user":
            last = dict(history[-1])
            last["content"] = f"{last.get('content', '')}\n\n{routing_hint}"
            history = [*history[:-1], last]

        return [{"role": "system", "content": sys_prompt}, *history]
    