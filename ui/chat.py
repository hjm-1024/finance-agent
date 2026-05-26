"""Tab 2 — 대화형 챗."""
from __future__ import annotations

import streamlit as st

from agent.orchestrator import answer as agent_answer

INTENT_LABEL = {
    "consumption_qa": "소비 분석",
    "saving_advice": "절약 가이드",
    "tax_explain": "절세 설명",
    "term_explain": "용어 설명",
}


def render(df, salary: int, salary_day: int, analysis: dict | None):
    st.caption("로컬 LLM(Ollama)으로 동작합니다. 거래내역은 외부로 전송되지 않습니다.")

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    # 빠른 질문 버튼
    qa_quick = [
        "내 소비에서 가장 많이 쓰는 항목이 뭐야?",
        "식비를 줄이면 한 달에 얼마나 더 저축할 수 있어?",
        "연금저축이랑 IRP 차이가 뭐야?",
        "ISA는 어떤 사람한테 좋아?",
        "기준금리가 뭐야? 지금 얼마야?",
    ]
    qcols = st.columns(len(qa_quick))
    quick_picked = None
    for i, q in enumerate(qa_quick):
        if qcols[i].button(q, use_container_width=True, key=f"quick_{i}"):
            quick_picked = q

    # 히스토리 표시
    for entry in st.session_state.chat_history:
        with st.chat_message(entry["role"]):
            st.markdown(entry["content"])
            if entry["role"] == "assistant" and entry.get("meta"):
                meta = entry["meta"]
                badges = [f"분류: {INTENT_LABEL.get(meta['intent'], meta['intent'])}"]
                if meta.get("tool_calls"):
                    badges.append("도구: " + ", ".join(t["name"] for t in meta["tool_calls"]))
                if meta.get("citations"):
                    cite_str = ", ".join(f"{c['source']}/{c['heading']}" for c in meta["citations"])
                    badges.append(f"인용: {cite_str}")
                st.caption(" · ".join(badges))

    # 입력
    user_q = st.chat_input("재무·소비·절세에 대해 물어보세요…")
    if quick_picked and not user_q:
        user_q = quick_picked

    if not user_q:
        return

    st.session_state.chat_history.append({"role": "user", "content": user_q})
    with st.chat_message("user"):
        st.markdown(user_q)

    with st.chat_message("assistant"):
        with st.spinner("로컬 모델 추론 중… (qwen3:14b-q4_K_M 및 bge-m3 사용 중)"):
            session = {
                "df": df,
                "salary": salary,
                "salary_day": salary_day,
                "analysis": analysis,
            }
            try:
                resp = agent_answer(user_q, session=session)
            except Exception as e:  # noqa: BLE001
                st.error(f"에이전트 오류: {e}")
                return
        st.markdown(resp.answer)
        badges = [f"분류: {INTENT_LABEL.get(resp.intent, resp.intent)}"]
        if resp.tool_calls:
            badges.append("도구: " + ", ".join(t["name"] for t in resp.tool_calls))
        if resp.citations:
            cite_str = ", ".join(f"{c['source']}/{c['heading']}" for c in resp.citations)
            badges.append(f"인용: {cite_str}")
        st.caption(" · ".join(badges))

    st.session_state.chat_history.append({
        "role": "assistant",
        "content": resp.answer,
        "meta": {
            "intent": resp.intent,
            "tool_calls": resp.tool_calls,
            "citations": resp.citations,
        },
    })
