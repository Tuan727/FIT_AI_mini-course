from typing import Literal
from pydantic import BaseModel, Field


class IntentClassification(BaseModel):
    intent: Literal[
        "check_stock",
        "advise_size",
        "check_order",
        "get_promotions",
        "request_return",
        "other",
    ] = Field(description="Ý định chính của khách hàng.")
    order_id: str | None = Field(
        default=None, description="Mã đơn hàng nếu khách có đề cập (vd: '53808')."
    )
    phone: str | None = Field(
        default=None, description="Số điện thoại khách hàng nếu có đề cập."
    )