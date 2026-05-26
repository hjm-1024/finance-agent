"""Streamlit 진입점 — 사회초년생 재무 보조 에이전트."""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from agent import llm
from agent.data_pipeline import load_and_prepare
from agent.rag import is_built as rag_is_built
from tools.consumption import analyze_dataframe
from ui import chat as chat_tab
from ui import dashboard as dashboard_tab

PROJECT_ROOT = Path(__file__).resolve().parent
SAMPLE_PATH = PROJECT_ROOT / "data" / "samples" / "sample_mydata.csv"

st.set_page_config(
    page_title="사회초년생 재무 보조 에이전트",
    page_icon="🪙",
    layout="wide",
)

st.title("🪙 사회초년생 재무 보조 에이전트")
st.caption(
    "거래내역 CSV·월급·급여일을 입력하면 로컬 LLM 이 분석합니다. "
    "모든 추론은 localhost 에서만 수행되며 데이터는 외부로 전송되지 않습니다."
)

# ----- 사이드바: 입력 -----
with st.sidebar:
    st.header("📂 입력")
    uploaded = st.file_uploader("거래내역 CSV", type=["csv"], accept_multiple_files=False)
    use_sample = st.checkbox("샘플 CSV 사용 (sample_mydata.csv)", value=True if not uploaded else False)

    mapper_choice = st.selectbox(
        "은행 양식",
        options=["자동감지", "mydata", "shinhan"],
        index=0,
        help="자동감지로 두면 헤더 매칭으로 추정합니다.",
    )

    st.divider()
    salary = st.number_input("월급 (세후 원)", min_value=0, value=2_900_000, step=10_000)
    salary_day = st.number_input("급여일 (1-28)", min_value=1, max_value=28, value=25)
    months = st.number_input("분석 기간 (개월)", min_value=1, max_value=12, value=1)
    target_saving = st.number_input("(선택) 월 저축 목표 (원)", min_value=0, value=500_000, step=10_000)

    st.divider()
    if st.button("🔍 분석 시작", type="primary", use_container_width=True):
        # CSV 경로 결정
        if uploaded is not None:
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
            tmp.write(uploaded.getvalue())
            tmp.flush()
            csv_path = tmp.name
        elif use_sample:
            csv_path = str(SAMPLE_PATH)
        else:
            st.error("CSV를 업로드하거나 샘플 사용을 체크해주세요.")
            csv_path = None

        if csv_path:
            try:
                mapper = None if mapper_choice == "자동감지" else mapper_choice
                df = load_and_prepare(csv_path, salary_day=int(salary_day), months=int(months), mapper_name=mapper)
                analysis = analyze_dataframe(df, salary=int(salary))
                st.session_state["df"] = df
                st.session_state["analysis"] = analysis
                st.session_state["salary"] = int(salary)
                st.session_state["salary_day"] = int(salary_day)
                st.session_state["target_saving"] = int(target_saving)
                st.success(f"분석 완료 — {len(df)}건 거래, 총지출 {analysis['total_spend']:,}원")
            except Exception as e:  # noqa: BLE001
                st.error(f"분석 실패: {e}")

    st.divider()
    st.subheader("🩺 시스템 상태")
    if st.button("Ollama 상태 점검", use_container_width=True):
        st.session_state["health"] = llm.health_check()
    if "health" in st.session_state:
        h = st.session_state["health"]
        if h.get("ok"):
            st.success(f"Ollama OK ({h['host']})")
            st.write(f"메인 모델: {'✅' if h['main_model_ready'] else '❌'} `{llm.DEFAULT_MODEL}`")
            st.write(f"임베딩 모델: {'✅' if h['embed_model_ready'] else '❌'} `{llm.EMBED_MODEL}`")
        else:
            st.error(f"Ollama 연결 실패: {h.get('error')}")
    if not rag_is_built():
        st.warning("RAG 인덱스가 비어있습니다. `python -m agent.rag --build` 를 먼저 실행하세요.")

# ----- 메인: 탭 -----
tab1, tab2 = st.tabs(["📊 대시보드", "💬 대화창"])

with tab1:
    dashboard_tab.render(
        df=st.session_state.get("df"),
        analysis=st.session_state.get("analysis"),
    )

with tab2:
    if "df" not in st.session_state:
        st.info("좌측에서 먼저 분석을 실행해주세요. (분석 결과가 대화 컨텍스트로 자동 주입됩니다)")
    chat_tab.render(
        df=st.session_state.get("df"),
        salary=st.session_state.get("salary", 0),
        salary_day=st.session_state.get("salary_day", 25),
        analysis=st.session_state.get("analysis"),
    )
