"""예금/적금 상품 조회 Tool — 정적 CSV (data/static/deposit_products.csv) 검색."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PRODUCTS_PATH = PROJECT_ROOT / "data" / "static" / "deposit_products.csv"


def _load() -> pd.DataFrame:
    df = pd.read_csv(PRODUCTS_PATH)
    df["base_rate"] = pd.to_numeric(df["base_rate"], errors="coerce").fillna(0)
    df["max_rate"] = pd.to_numeric(df["max_rate"], errors="coerce").fillna(0)
    df["duration_months"] = pd.to_numeric(df["duration_months"], errors="coerce").fillna(0).astype(int)
    return df


def deposit_lookup(
    product_type: Optional[str] = None,
    min_rate: float = 0.0,
    duration_months: Optional[int] = None,
    top_n: int = 5,
) -> list[dict]:
    """반환: 최대 금리 내림차순 상위 N개 상품."""
    df = _load()
    if product_type and product_type != "전체":
        df = df[df["product_type"].str.contains(product_type, na=False)]
    if min_rate:
        df = df[df["max_rate"] >= float(min_rate)]
    if duration_months is not None:
        # ±3개월 허용
        df = df[(df["duration_months"] - int(duration_months)).abs() <= 3]
    df = df.sort_values("max_rate", ascending=False).head(top_n)
    return df.to_dict(orient="records")


TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "deposit_lookup",
        "description": (
            "예금·적금·파킹통장·연금저축·IRP·ISA 상품 정보를 정적 데이터에서 조회한다. "
            "사용자가 '추천 적금', '금리 높은 예금', '파킹통장 비교' 등을 물으면 호출한다. "
            "단, 본 데이터는 데모용 스냅샷이며 실제 가입 전 공식 공시 확인이 필요함을 답변에 포함시킬 것."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_type": {
                    "type": "string",
                    "description": "상품 유형 (적금, 정기예금, 파킹통장, 연금저축, IRP, ISA, 전체)",
                    "default": "전체",
                },
                "min_rate": {"type": "number", "description": "최소 최대금리(%)", "default": 0.0},
                "duration_months": {"type": "integer", "description": "원하는 가입기간 (개월)"},
                "top_n": {"type": "integer", "description": "반환할 최대 개수", "default": 5},
            },
            "required": [],
        },
    },
}
