"""Tab 1 — 대시보드 화면."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st


CAT_COLOR = {
    "양호": "#16a34a",
    "주의": "#f59e0b",
    "과다": "#dc2626",
    "부족": "#f59e0b",
    "심각부족": "#dc2626",
    "정보없음": "#6b7280",
}


def render(df: pd.DataFrame | None, analysis: dict | None):
    if df is None or analysis is None:
        st.info("좌측에서 거래내역 CSV, 월급, 급여일을 입력하고 **분석 시작** 을 눌러주세요.")
        return

    # 상단 요약 카드
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("분석 기간", analysis.get("period") or "-")
    c2.metric("총 지출", f"{analysis['total_spend']:,}원")
    c3.metric(
        "예산 사용률",
        f"{(analysis.get('budget_use_ratio') or 0) * 100:.1f}%",
        delta=f"{analysis['saving_inflow']:,}원 저축됨",
    )
    c4.metric(
        "절약 가능액 (추정)",
        f"{analysis['savable_estimate']:,}원",
        help="권장 비중을 적용하면 추가로 줄일 수 있는 금액",
    )

    st.markdown("---")

    # 카테고리별 지출
    left, right = st.columns([1.2, 1])
    with left:
        st.subheader("카테고리별 지출 비중")
        by_cat = analysis["by_category"]
        if by_cat:
            cat_df = pd.DataFrame([
                {"카테고리": k, "금액": v["amount"], "비중": v["ratio"], "상태": v["status"]}
                for k, v in by_cat.items()
            ])
            fig = px.pie(cat_df, names="카테고리", values="금액", hole=0.45)
            fig.update_traces(textposition="inside", textinfo="percent+label")
            fig.update_layout(showlegend=False, margin=dict(l=10, r=10, t=10, b=10))
            st.plotly_chart(fig, use_container_width=True)

    with right:
        st.subheader("권장 비중 대비")
        rows = []
        for cat, info in by_cat.items():
            if info.get("recommend") is None:
                continue
            rows.append({
                "카테고리": cat,
                "실제(%)": round(info["ratio"] * 100, 1),
                "권장(%)": round(info["recommend"] * 100, 1),
                "경고선(%)": round((info.get("warn") or 0) * 100, 1),
                "상태": info["status"],
            })
        if rows:
            bench_df = pd.DataFrame(rows).sort_values("실제(%)", ascending=False)
            fig = px.bar(
                bench_df,
                x="카테고리",
                y=["실제(%)", "권장(%)"],
                barmode="group",
                color_discrete_sequence=["#3b82f6", "#cbd5e1"],
            )
            fig.update_layout(yaxis_title="비중(%)", legend_title="", margin=dict(l=10, r=10, t=10, b=10))
            st.plotly_chart(fig, use_container_width=True)

    st.markdown("---")
    st.subheader("일별 지출 추이")
    expenses = df[df["amount"] < 0].copy()
    expenses["abs"] = expenses["amount"].abs()
    daily = expenses.groupby("tx_date")["abs"].sum().reset_index()
    if not daily.empty:
        fig = px.line(daily, x="tx_date", y="abs", markers=True)
        fig.update_layout(yaxis_title="지출(원)", xaxis_title="", margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("---")
    cols = st.columns(2)
    with cols[0]:
        st.subheader("과소비 Top 3")
        if analysis["top_overspend"]:
            ov_df = pd.DataFrame(analysis["top_overspend"])
            ov_df["금액(원)"] = ov_df["amount"].map(lambda x: f"{x:,}")
            ov_df["권장초과(%p)"] = ov_df["gap_pp"]
            st.dataframe(
                ov_df[["category", "금액(원)", "권장초과(%p)", "status"]].rename(
                    columns={"category": "카테고리", "status": "상태"}
                ),
                hide_index=True,
                use_container_width=True,
            )
        else:
            st.info("권장 비중 대비 과소비 항목이 없습니다. 잘하고 있어요.")

    with cols[1]:
        st.subheader("검토 필요 거래")
        review_df = df[df["needs_review"] == True][["tx_date", "merchant", "amount", "category"]]
        if not review_df.empty:
            st.dataframe(review_df, hide_index=True, use_container_width=True)
            st.caption(f"자동분류 실패 → 기본 카테고리로 처리된 {len(review_df)}건")
        else:
            st.success("모든 거래가 자동 분류되었습니다.")

    with st.expander("전체 거래내역 보기"):
        st.dataframe(df, hide_index=True, use_container_width=True)
