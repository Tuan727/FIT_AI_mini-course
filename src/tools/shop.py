import json
from datetime import datetime, timezone
from typing import Any
from src.config import DATA_DIR

STOCK_FILE = DATA_DIR / "stock.json"
ORDERS_FILE = DATA_DIR / "orders.json"
SIZE_FILE = DATA_DIR / "size_chart.json"
PROMO_FILE = DATA_DIR / "promotions.json"
POLICY_FILE = DATA_DIR / "return_policy.json"


def _load_json(path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _save_json(path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _find_product(query: str, products: list[dict[str, Any]]) -> dict[str, Any] | None:
    q = query.strip().lower()
    for p in products:
        if q == p["id"].lower() or q in p["name"].lower():
            return p
        if any(q in alias.lower() or alias.lower() in q for alias in p.get("aliases", [])):
            return p
    return None


# --- 1. Kiểm tra tồn kho ---
def check_stock(query: str, color: str | None = None, size: str | None = None) -> str:
    products = _load_json(STOCK_FILE)
    product = _find_product(query, products)
    if not product:
        names = ", ".join(f"{p['name']} ({p['id']})" for p in products)
        return f"Không tìm thấy sản phẩm '{query}'. Các sản phẩm hiện có: {names}."

    stock_map: dict[str, dict[str, int]] = product["stock"]
    lines = [
        f"Sản phẩm: {product['name']} (Mã: {product['id']}) | Giá: {product['price_vnd']:,}đ | Form: {product['fit']}"
    ]

    # Lọc màu nếu có
    colors = list(stock_map.keys())
    if color:
        matched_colors = [c for c in colors if c.lower() == color.strip().lower()]
        if not matched_colors:
            return f"{lines[0]}\nKhông có màu '{color}'. Các màu hiện có: {', '.join(colors)}."
        colors = matched_colors

    for c in colors:
        sizes_dict = stock_map[c]
        if size:
            sz = size.strip().upper()
            if sz not in sizes_dict:
                lines.append(f"- Màu {c}: Không có size '{sz}'.")
            else:
                qty = sizes_dict[sz]
                status = f"Còn {qty} sản phẩm" if qty > 0 else "Hết hàng"
                lines.append(f"- Màu {c}, Size {sz}: {status}")
        else:
            avail = [f"{s} ({q})" for s, q in sizes_dict.items() if q > 0]
            avail_text = ", ".join(avail) if avail else "Hết tất cả size"
            lines.append(f"- Màu {c}: {avail_text}")

    return "\n".join(lines)


# --- 2. Tư vấn size ---
def advise_size(
    product_query: str,
    height_cm: float | None = None,
    weight_kg: float | None = None,
    chest_cm: float | None = None,
    waist_cm: float | None = None,
    hip_cm: float | None = None,
) -> str:
    products = _load_json(STOCK_FILE)
    size_data = _load_json(SIZE_FILE)

    product = _find_product(product_query, products)
    category = product["category"] if product else "top"
    fit = product["fit"] if product else "regular"
    prod_label = f"{product['name']} (form {fit})" if product else product_query

    chart: dict[str, dict[str, list[float]]] = size_data["charts"].get(category, {})
    fit_note = size_data["fit_notes"].get(fit, "")

    measures = {
        "height_cm": height_cm,
        "weight_kg": weight_kg,
        "chest_cm": chest_cm,
        "waist_cm": waist_cm,
        "hip_cm": hip_cm,
    }
    provided = {k: v for k, v in measures.items() if v is not None}

    if not provided:
        return (
            f"Bảng size cho {prod_label} (nhóm {category}):\n"
            + "\n".join(f"- Size {sz}: {spec}" for sz, spec in chart.items())
            + f"\nLưu ý form: {fit_note}"
        )

    # Chấm điểm khớp theo từng size (ưu tiên size lớn hơn nếu nằm ở ranh giới)
    best_size = None
    best_score = -1
    for sz, spec in chart.items():
        score = 0
        for key, val in provided.items():
            if key in spec:
                low, high = spec[key]
                if low <= val <= high:
                    score += 2
                elif abs(val - low) <= 2 or abs(val - high) <= 2:
                    score += 1
        if score >= best_score:
            best_score = score
            best_size = sz

    return (
        f"Sản phẩm: {prod_label}\n"
        f"Số đo khách cung cấp: {provided}\n"
        f"Size đề xuất phù hợp nhất: {best_size}\n"
        f"Thông số chuẩn size {best_size}: {chart.get(best_size)}\n"
        f"Lưu ý form dáng: {fit_note}"
    )


# --- 3. Kiểm tra tình trạng đơn hàng ---
def _format_order(order: dict, products: dict[str, dict]) -> str:
    items_lines = []
    for it in order.get("items", []):
        prod = products.get(it["product_id"], {})
        p_name = prod.get("name", it["product_id"])
        unit_price = (
            it.get("unit_price_vnd")
            or it.get("price_vnd")
            or it.get("price")
            or prod.get("price_vnd", 0)
        )
        items_lines.append(
            f"  + {p_name} ({it.get('variant', '?')}, size {it.get('size', '?')}) "
            f"x{it.get('quantity', 1)} - {unit_price:,}đ"
        )

    timeline_lines = [
        f"  + {ev['timestamp']}: {ev['event']}" for ev in order.get("timeline", [])
    ]
    ret_text = (
        json.dumps(order["return_info"], ensure_ascii=False)
        if order.get("return_info")
        else "Chưa có"
    )
    customer = order.get("customer", {})
    total_vnd = order.get("total_vnd", 0)
    discount_rate = order.get("discount_rate", 0)
    final_vnd = order.get("final_vnd", total_vnd)

    return (
        f"Đơn hàng #{order['id']} | Trạng thái: {order.get('status', 'Không rõ')}\n"
        f"Khách hàng: {customer.get('name', '?')} - SĐT: {customer.get('phone', '?')} - Đ/c: {customer.get('address', '?')}\n"
        f"Sản phẩm:\n" + "\n".join(items_lines) + "\n"
        f"Tổng tiền: {total_vnd:,}đ | Giảm giá: {int(discount_rate * 100)}% ({order.get('promo_code') or 'Không'}) | Thành tiền: {final_vnd:,}đ\n"
        f"Lịch sử đơn:\n" + "\n".join(timeline_lines) + "\n"
        f"Yêu cầu hoàn hàng: {ret_text}"
    )


def check_order(order_id: str | None = None, phone: str | None = None) -> str:
    oid = order_id.strip() if order_id else None
    ph = phone.strip() if phone else None

    if not oid and not ph:
        return "Vui lòng cung cấp ít nhất mã đơn hàng (order_id) hoặc số điện thoại (phone) để tra cứu."

    orders = _load_json(ORDERS_FILE)
    products = {p["id"]: p for p in _load_json(STOCK_FILE)}

    # Trường hợp 1: Có mã đơn -> tìm chính xác (và đối chiếu SĐT nếu có)
    if oid:
        order = next((o for o in orders if o["id"] == oid), None)
        if not order:
            return f"Không tìm thấy đơn hàng có mã '{oid}'."
        if ph and order["customer"]["phone"] != ph:
            return "Số điện thoại không khớp với thông tin đơn hàng."
        return _format_order(order, products)

    # Trường hợp 2: Chỉ có SĐT -> trả về tất cả đơn thuộc SĐT đó
    matched = [o for o in orders if o["customer"]["phone"] == ph]
    if not matched:
        return f"Không tìm thấy đơn hàng nào gắn với số điện thoại '{ph}'."
    if len(matched) == 1:
        return _format_order(matched[0], products)

    header = f"Tìm thấy {len(matched)} đơn hàng cho SĐT {ph}:\n\n"
    return header + "\n\n---\n\n".join(_format_order(o, products) for o in matched)


# --- 4. Giới thiệu chương trình khuyến mãi ---
def get_promotions(order_total_vnd: int | None = None) -> str:
    promos = [p for p in _load_json(PROMO_FILE) if p.get("is_active")]
    if not promos:
        return "Hiện tại UShop chưa có chương trình khuyến mãi nào đang áp dụng."

    lines = ["Các chương trình khuyến mãi hiện có tại UShop:"]
    for p in promos:
        line = f"- Mã [{p['code']}] {p['title']}: {p['description']} (Đơn tối thiểu: {p['min_order_vnd']:,}đ)"
        if order_total_vnd is not None:
            if order_total_vnd >= p["min_order_vnd"]:
                saved = int(order_total_vnd * p["discount_value"])
                line += f" -> ĐỦ ĐIỀU KIỆN (Tiết kiệm {saved:,}đ)"
            else:
                lack = p["min_order_vnd"] - order_total_vnd
                line += f" -> Chưa đủ điều kiện (Cần mua thêm {lack:,}đ)"
        lines.append(line)

    return "\n".join(lines)


# --- 5. Yêu cầu hoàn hàng ---
def request_return(
    order_id: str,
    phone: str | None = None,
    reason_code: str | None = None,
    note: str = "",
) -> str:
    policy = _load_json(POLICY_FILE)
    reasons_map: dict[str, Any] = policy["reasons"]

    # Nếu chưa đủ thông tin -> trả về chính sách để agent hướng dẫn khách
    if not phone or not reason_code:
        reasons_text = "\n".join(
            f"- {code}: {info['label']} ({info['refund_type']})"
            for code, info in reasons_map.items()
        )
        return (
            "Chính sách hoàn hàng UShop:\n"
            + "\n".join(f"- {c}" for c in policy["conditions"])
            + f"\nCác mã lý do hợp lệ:\n{reasons_text}\n"
            "Vui lòng cung cấp đủ: mã đơn hàng, số điện thoại đặt hàng và lý do hoàn hàng."
        )

    if reason_code not in reasons_map:
        return f"Mã lý do '{reason_code}' không hợp lệ. Các mã hợp lệ: {', '.join(reasons_map.keys())}."

    orders = _load_json(ORDERS_FILE)
    order = next((o for o in orders if o["id"] == order_id.strip()), None)
    if not order:
        return f"Không tìm thấy đơn hàng '{order_id}'."

    if order["customer"]["phone"] != phone.strip():
        return "Xác thực thất bại: Số điện thoại không khớp với đơn hàng."

    status = order["status"]
    if status not in policy["eligible_order_status"]:
        guide = policy["status_guidance"].get(status, "Đơn hàng chưa ở trạng thái giao thành công.")
        return f"Không thể tạo yêu cầu hoàn hàng cho đơn #{order_id} (trạng thái hiện tại: {status}). {guide}"

    if order.get("return_info"):
        return f"Đơn hàng #{order_id} đã có yêu cầu hoàn hàng trước đó: {order['return_info']}."

    reason_detail = reasons_map[reason_code]
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    order["return_info"] = {
        "status": "requested",
        "reason_code": reason_code,
        "reason_label": reason_detail["label"],
        "shipping_fee_payer": reason_detail["shipping_fee_payer"],
        "refund_type": reason_detail["refund_type"],
        "note": note,
        "requested_at": now_iso,
    }
    order["timeline"].append({"event": "return_requested", "timestamp": now_iso})
    _save_json(ORDERS_FILE, orders)

    return (
        f"Đã ghi nhận yêu cầu hoàn hàng cho đơn #{order_id} thành công!\n"
        f"- Lý do: {reason_detail['label']}\n"
        f"- Hướng xử lý: {reason_detail['refund_type']}\n"
        f"- Phí vận chuyển hoàn hàng do: {'UShop chịu' if reason_detail['shipping_fee_payer'] == 'shop' else 'Khách hàng thanh toán'}"
    )


# --- Schema khai báo cho LLM ---
SHOP_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "check_stock",
            "description": "Kiểm tra tình trạng còn hàng, màu sắc, size và giá của sản phẩm tại UShop.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Tên sản phẩm, tên tiếng Việt hoặc mã sản phẩm (vd: 'T-shirt', 'áo thun', 'ts1').",
                    },
                    "color": {
                        "type": "string",
                        "description": "Màu sắc cần kiểm tra (vd: 'White', 'Black', 'Blue'). Bỏ trống nếu muốn xem tất cả màu.",
                    },
                    "size": {
                        "type": "string",
                        "description": "Kích cỡ cần kiểm tra (S, M, L, XL, XXL, XXXL). Bỏ trống nếu muốn xem tất cả size.",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "advise_size",
            "description": "Tư vấn chọn size quần áo phù hợp dựa trên sản phẩm và số đo cơ thể của khách.",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_query": {
                        "type": "string",
                        "description": "Tên hoặc mã sản phẩm khách muốn mua (vd: 'Jeans', 'áo khoác', 'ts1').",
                    },
                    "height_cm": {"type": "number", "description": "Chiều cao của khách (cm)."},
                    "weight_kg": {"type": "number", "description": "Cân nặng của khách (kg)."},
                    "chest_cm": {"type": "number", "description": "Vòng ngực (cm, nếu có)."},
                    "waist_cm": {"type": "number", "description": "Vòng eo (cm, nếu có)."},
                    "hip_cm": {"type": "number", "description": "Vòng mông (cm, nếu có)."},
                },
                "required": ["product_query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_order",
            "description": "Tra cứu trạng thái, chi tiết sản phẩm và lịch sử giao hàng của một đơn hàng. Cần ít nhất order_id hoặc phone.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "Mã đơn hàng (vd: '53805').",
                    },
                    "phone": {
                        "type": "string",
                        "description": "Số điện thoại khách đặt hàng để đối chiếu (nếu khách cung cấp).",
                    },
                },
                "required": []
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_promotions",
            "description": "Lấy danh sách chương trình khuyến mãi hiện có và kiểm tra điều kiện áp dụng theo giá trị đơn.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_total_vnd": {
                        "type": "integer",
                        "description": "Tổng giá trị đơn hàng dự kiến của khách (VNĐ) để kiểm tra mức giảm.",
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_return",
            "description": "Xem chính sách hoàn hàng hoặc tạo yêu cầu hoàn hàng cho đơn đã giao thành công.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "Mã đơn hàng cần hoàn.",
                    },
                    "phone": {
                        "type": "string",
                        "description": "Số điện thoại đặt hàng để xác thực chủ đơn.",
                    },
                    "reason_code": {
                        "type": "string",
                        "enum": ["defective_item", "wrong_item", "size_exchange", "change_of_mind"],
                        "description": "Mã lý do hoàn hàng: defective_item (lỗi NSX), wrong_item (giao sai), size_exchange (đổi size), change_of_mind (đổi ý).",
                    },
                    "note": {
                        "type": "string",
                        "description": "Ghi chú chi tiết thêm từ khách hàng (tình trạng sản phẩm, size muốn đổi...).",
                    },
                },
                "required": ["order_id"],
            },
        },
    },
]

SHOP_HANDLERS = {
    "check_stock": check_stock,
    "advise_size": advise_size,
    "check_order": check_order,
    "get_promotions": get_promotions,
    "request_return": request_return,
}