from src.agent import Agent


def main() -> None:
    agent = Agent(session_id="default")

    print("=" * 55)
    print("Chào mừng bạn đến với UShop! Mình là trợ lý CSKH của shop.")
    print("Mình có thể hỗ trợ bạn:")
    print("  • Kiểm tra tồn kho & giá sản phẩm")
    print("  • Tư vấn chọn size theo số đo")
    print("  • Tra cứu tình trạng đơn hàng")
    print("  • Thông tin khuyến mãi hiện có")
    print("  • Hỗ trợ yêu cầu đổi/hoàn hàng")
    print("-" * 55)
    print("(Gõ '/clear' để bắt đầu cuộc trò chuyện mới, '/exit' để thoát)")
    print("=" * 55)

    while True:
        user_input = input("\nKhách hàng: ").strip()
        if not user_input:
            continue
        if user_input in {"/exit", "exit", "quit"}:
            print("\nUShop: Cảm ơn bạn đã ghé thăm UShop. Hẹn gặp lại bạn nhé!")
            break
        if user_input == "/clear":
            agent.memory.clear_session(agent.session_id)
            print("\n[Hệ thống] Đã làm mới cuộc trò chuyện.")
            continue

        reply = agent.chat(user_input)
        print(f"\nUShop: {reply}")


if __name__ == "__main__":
    main()