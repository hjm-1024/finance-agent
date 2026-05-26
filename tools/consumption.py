"""소비분석 Tool — 표준화된 거래내역 DataFrame 으로 한 달 소비 패턴을 요약."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd
import yaml

from agent.data_pipeline import load_and_prepare

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS_PATH = PROJECT_ROOT / "data" / "consumption_benchmarks.yaml"


def _load_benchmarks() -> dict:
    return yaml.safe_load(BENCHMARKS_PATH.read_text(encoding="utf-8"))


def analyze_dataframe(
    df: pd.DataFrame,
    salary: int,
    *,
    period_label: Optional[str] = None,
) -> dict:
    """이미 정규화·필터된 DataFrame 으로부터 분석 결과 산출.

    사용처:
      * UI 대시보드: 한 번 정규화한 df 를 그대로 넘김
      * LLM Tool: orchestrator 가 세션 df 를 넘김
    """
    bench = _load_benchmarks()
    inverse = set(bench.get("inverse_categories", []))

    # 지출만 집계 (음수). 수입·저축 입금은 별도 처리.
    expenses = df[df["amount"] < 0].copy()
    expenses["abs_amount"] = expenses["amount"].abs()

    total_spend = int(expenses["abs_amount"].sum())
    by_cat = (
        expenses.groupby("category")["abs_amount"].sum().sort_values(ascending=False)
    )
    by_category: dict[str, dict] = {}
    overspend: list[dict] = []
    for cat, amt in by_cat.items():
        ratio = amt / salary if salary > 0 else 0.0
        b = bench["categories"].get(cat, {})
        recommend = b.get("recommend")
        warn = b.get("warn")
        gap_pp = None
        status = "정보없음"
        if recommend is not None:
            gap_pp = (ratio - recommend) * 100  # percentage points
            if cat in inverse:
                # 저축류: 권장보다 낮으면 경고
                status = "양호" if ratio >= recommend else ("부족" if ratio >= warn else "심각부족")
            else:
                if ratio <= recommend:
                    status = "양호"
                elif ratio <= warn:
                    status = "주의"
                else:
                    status = "과다"
        entry = {
            "amount": int(amt),
            "ratio": round(float(ratio), 4),
            "recommend": recommend,
            "warn": warn,
            "gap_pp": round(gap_pp, 1) if gap_pp is not None else None,
            "status": status,
        }
        by_category[cat] = entry
        if status in ("주의", "과다"):
            overspend.append({
                "category": cat,
                "amount": int(amt),
                "ratio": round(float(ratio), 4),
                "gap_pp": round(gap_pp, 1) if gap_pp is not None else None,
                "status": status,
            })

    # 저축 입금 (사용자가 저축통장으로 자동이체한 금액)
    saving_inflow = int(df[(df["category"] == "저축/투자") & (df["amount"] < 0)]["amount"].abs().sum())

    # 권장 비중 적용 시 절약 가능액
    savable = 0
    for cat, entry in by_category.items():
        if cat in inverse:
            continue
        rec = entry.get("recommend")
        if rec is None:
            continue
        rec_amount = rec * salary
        if entry["amount"] > rec_amount:
            savable += int(entry["amount"] - rec_amount)

    period = period_label
    if period is None and not df.empty:
        s = df.attrs.get("period_start", df["tx_date"].min())
        e = df.attrs.get("period_end", df["tx_date"].max())
        period = f"{s} ~ {e}"

    return {
        "period": period,
        "salary": salary,
        "total_spend": total_spend,
        "saving_inflow": saving_inflow,
        "budget_use_ratio": round(total_spend / salary, 4) if salary > 0 else None,
        "by_category": by_category,
        "top_overspend": overspend[:3],
        "savable_estimate": savable,
        "needs_review_count": int(df.get("needs_review", pd.Series(dtype=bool)).sum()),
        "n_transactions": int(len(df)),
    }


def consumption_analyzer(
    csv_path: str,
    salary: int,
    salary_day: int,
    months: int = 1,
    mapper_name: Optional[str] = None,
) -> dict:
    """Tool 진입점 — CSV 경로로부터 끝까지 한번에 분석."""
    df = load_and_prepare(csv_path, salary_day=salary_day, months=months, mapper_name=mapper_name)
    return analyze_dataframe(df, salary=salary)


# OpenAI/Ollama function-calling 스키마
TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "consumption_analyzer",
        "description": (
            "사용자가 업로드한 거래내역 CSV 를 받아 한 달 카테고리별 지출, 과소비 항목, "
            "저축 가능액을 분석해 반환한다. 사용자가 '내 소비', '얼마 썼는지', "
            "'어디에 많이 썼는지', '절약 가능액' 등을 물으면 호출한다."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "months": {"type": "integer", "description": "분석할 개월 수 (기본 1)", "default": 1}
            },
            "required": [],
        },
    },
}
