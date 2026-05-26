"""에이전트 오케스트레이터.

흐름:
  1. 의도 분류 (consumption_qa / saving_advice / tax_explain / term_explain)
  2. 의도별로 (a) 사용자 분석 컨텍스트 주입 (b) RAG 검색 (c) 사전 도구 호출
  3. 최종 답변 생성 (필요 시 function-calling 1회 루프)

설계 메모:
  function-calling 발화 신뢰도 개선을 위해 절세 계산처럼 수치가 중요한 질문은
  모델 호출에 맡기지 않고 orchestrator 가 사용자 메시지에서 숫자를 추출해
  **사전 호출(pre-call)** 후 결과를 system context 에 주입한다.
  function-calling 은 보조 경로로만 둔다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Optional

from agent import llm
from agent.prompts import INTENT_CLASSIFIER_PROMPT, INTENT_SYSTEM_ADDENDUM, SYSTEM_PROMPT, build_user_context
from pathlib import Path

from agent.rag import search as rag_search
from agent.rag import search_balanced as rag_search_balanced

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ECOS_SNAPSHOT_PATH = PROJECT_ROOT / "data" / "static" / "ecos_snapshot.json"


def _load_ecos_snapshot() -> dict:
    try:
        return json.loads(ECOS_SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
from tools import consumption as t_consumption
from tools import deposit as t_deposit
from tools import tax as t_tax

INTENT_TO_RAG_FILTER = {
    "consumption_qa": ["saving_guide.md", "consumption_benchmark_v1.1.xlsx"],
    "saving_advice": ["saving_guide.md", "tax_saving.md", "consumption_benchmark_v1.1.xlsx"],
    "tax_explain": ["tax_guide_2026.docx", "tax_saving.md", "economic_terms.md"],
    "term_explain": ["economy_terms_800.pdf", "economic_terms.md", "tax_saving.md"],
}

INTENT_TO_SOURCE_QUOTA = {
    "consumption_qa": {
        "saving_guide.md": 3,
        "consumption_benchmark_v1.1.xlsx": 3,
    },
    "saving_advice": {
        "saving_guide.md": 3,
        "consumption_benchmark_v1.1.xlsx": 2,
        "tax_saving.md": 1,
    },
    "tax_explain": {
        "tax_guide_2026.docx": 4,
        "tax_saving.md": 2,
        "economic_terms.md": 1,
    },
    # tax_saving.md 제거 — 절세 전략 문서가 용어 설명 맥락 오염
    "term_explain": {
        "economy_terms_800.pdf": 3,
        "economic_terms.md": 4,
    },
}

INTENT_TO_TOOLS = {
    "tax_explain": [t_tax.TOOL_SCHEMA, t_deposit.TOOL_SCHEMA],
    "saving_advice": [t_deposit.TOOL_SCHEMA],
    "consumption_qa": [],
    "term_explain": [],
}

VALID_INTENTS = list(INTENT_TO_RAG_FILTER.keys())


@dataclass
class AgentResponse:
    answer: str
    intent: str
    citations: list[dict]
    tool_calls: list[dict]
    raw_messages: list[dict]
    retrieved_passages: list[dict] = None  # eval Context Precision/Recall 계산용


_KEYWORD_INTENT: list[tuple[list[str], str]] = [
    (["용어", "뜻", "개념", "뭐야", "무엇", "설명", "알아야", "단어"], "term_explain"),
    (["연금저축", "irp", "isa", "세액공제", "환급", "비과세", "절세"], "tax_explain"),
    (["어떻게", "방법", "통장", "쪼개기", "줄이", "절약", "예산"], "saving_advice"),
    (["내 소비", "내소비", "이번 달", "얼마 썼", "가장 많이", "내 카테고리"], "consumption_qa"),
]


def classify_intent(question: str) -> str:
    prompt = INTENT_CLASSIFIER_PROMPT.format(question=question)
    resp = llm.chat(
        [{"role": "user", "content": prompt}],
        temperature=0.0,
        options={"num_predict": 12},
    )
    text = resp["message"]["content"].strip().lower()
    for v in VALID_INTENTS:
        if v in text:
            return v
    # LLM이 인식 못한 경우 — 키워드 기반 fallback
    q_lower = question.lower()
    for keywords, intent in _KEYWORD_INTENT:
        if any(kw in q_lower for kw in keywords):
            return intent
    return "consumption_qa"


INTENT_ANCHOR_QUERY = {
    "tax_explain": "연금저축 IRP ISA 세액공제 한도 환급 종합소득세 근로소득",
    "saving_advice": "예산 50/30/20 통장 쪼개기 절약 소비 비율 기준",
    "term_explain": "경제 용어 금리 인플레이션 GDP 환율 주식 채권",
    "consumption_qa": "소비 카테고리 식비 교통 문화 지출 비율",
}


def _rag_passages(question: str, intent: str, k: int = 7) -> list[dict]:
    """문서 quota 기반 source-balanced 검색.

    사용자 질문으로 먼저 검색하고, 앵커 쿼리로 보완한 뒤
    최종적으로 사용자 질문 기준 유사도(score 오름차순)로 정렬해 반환한다.
    score가 없는 항목은 뒤로 배치한다.
    """
    quota = INTENT_TO_SOURCE_QUOTA.get(intent, {})
    seen: dict[tuple[str, str], dict] = {}

    # 1차: 사용자 질문으로 검색 — score를 기록해 정렬에 사용
    for h in rag_search_balanced(question, source_quotas=quota):
        key = (h["source"], h["heading"])
        if key not in seen:
            seen[key] = h

    # 2차: 앵커 쿼리로 보완 (이미 추가된 키는 score 유지)
    anchor = INTENT_ANCHOR_QUERY.get(intent)
    if anchor:
        for h in rag_search_balanced(anchor, source_quotas=quota):
            key = (h["source"], h["heading"])
            if key not in seen:
                seen[key] = h

    # score 오름차순 정렬 (Chroma cosine distance — 낮을수록 관련도 높음)
    passages = sorted(seen.values(), key=lambda x: x.get("score") or 9.0)
    return passages[:k]


_AMOUNT_RE = re.compile(r"([0-9]{1,5})\s*만\s*원?|([0-9]{4,9})\s*원?")


def _extract_amount(text: str) -> Optional[int]:
    for m in _AMOUNT_RE.finditer(text):
        man = m.group(1)
        won = m.group(2)
        if man:
            return int(man) * 10_000
        if won:
            return int(won)
    return None


def _maybe_pre_call_tax(question: str, session: dict) -> Optional[dict]:
    """tax_explain 인텐트에서 사용자가 숫자를 줬으면 직접 tax_saving_calculator 호출."""
    q = question
    salary_match = re.search(r"(연봉|총급여|연소득|월급|연봉이)\s*[가-힣은는이가]*\s*([0-9,]+\s*(?:만\s*원?|원))", q)
    annual_salary = None
    if salary_match:
        annual_salary = _extract_amount(salary_match.group(2))
    if annual_salary is None and session.get("salary"):
        annual_salary = int(session["salary"]) * 12

    pension = _extract_after(q, r"연금저축[에가는을를도]*\s*([0-9,]+\s*(?:만\s*원?|원))")
    irp = _extract_after(q, r"IRP[에가는을를도]*\s*([0-9,]+\s*(?:만\s*원?|원))")
    isa = _extract_after(q, r"ISA[에가는을를도]*\s*([0-9,]+\s*(?:만\s*원?|원))")

    if annual_salary and any([pension, irp, isa]):
        return t_tax.tax_saving_calculator(
            annual_salary=annual_salary,
            pension_savings=pension or 0,
            irp_contrib=irp or 0,
            isa_contrib=isa or 0,
        )
    return None


def _extract_after(text: str, pattern: str) -> Optional[int]:
    m = re.search(pattern, text)
    if not m:
        return None
    return _extract_amount(m.group(1))


def _format_passages(passages: list[dict]) -> str:
    if not passages:
        return "(검색된 문서 없음)"
    blocks = []
    for i, p in enumerate(passages, 1):
        blocks.append(f"[{i}] <{p['source']} / {p['heading']}>\n{p['text']}")
    return "\n\n".join(blocks)


def _exec_tool_call(name: str, args: dict, session: dict) -> tuple[str, dict]:
    """LLM 의 tool_call 을 실제 함수에 디스패치."""
    try:
        if name == "tax_saving_calculator":
            res = t_tax.tax_saving_calculator(**args)
        elif name == "deposit_lookup":
            res = t_deposit.deposit_lookup(**args)
        elif name == "consumption_analyzer":
            df = session.get("df")
            salary = session.get("salary", 0)
            if df is None:
                res = {"error": "거래내역이 아직 업로드되지 않음"}
            else:
                res = t_consumption.analyze_dataframe(df, salary=salary)
        else:
            res = {"error": f"unknown tool: {name}"}
        summary = json.dumps(res, ensure_ascii=False)
        if len(summary) > 4000:
            summary = summary[:4000] + "..."
        return summary, {"name": name, "args": args, "result": res}
    except Exception as e:
        err = {"error": str(e), "tool": name}
        return json.dumps(err, ensure_ascii=False), {"name": name, "args": args, "error": str(e)}


def answer(
    question: str,
    *,
    session: Optional[dict] = None,
    intent_override: Optional[str] = None,
) -> AgentResponse:
    """session: {df, salary, salary_day, analysis} 형태의 사용자 상태."""
    session = session or {}
    intent = intent_override or classify_intent(question)
    passages = _rag_passages(question, intent)

    # 소비 분석 데이터는 실제로 필요한 인텐트에만 주입한다.
    # term_explain·tax_explain에 넣으면 LLM이 용어/절세 설명에 개인 데이터를 섞는 오류 발생.
    if intent in ("consumption_qa", "saving_advice"):
        user_ctx = build_user_context(session.get("analysis"))
    else:
        user_ctx = "(용어·절세 설명 모드 — 개인 소비 데이터 미사용)"

    citations = [{"source": p["source"], "heading": p["heading"]} for p in passages]
    tool_log: list[dict] = []

    pre_tool_block = ""
    if intent == "tax_explain":
        pre_res = _maybe_pre_call_tax(question, session)
        if pre_res is not None:
            tool_log.append({"name": "tax_saving_calculator", "args": pre_res["input"], "result": pre_res})
            pre_tool_block = (
                "## 사전 계산된 도구 결과 (이 수치를 그대로 사용할 것)\n"
                "도구: tax_saving_calculator\n"
                f"{json.dumps(pre_res, ensure_ascii=False, indent=2)}\n\n"
            )

    ecos_block = ""
    if intent in ("term_explain", "saving_advice", "tax_explain"):
        snap = _load_ecos_snapshot()
        if snap:
            ecos_block = (
                "## 최신 경제지표 스냅샷 (ECOS 기반, as_of="
                f"{snap.get('as_of')}) — 수치 인용 시 그대로 사용\n"
                f"{json.dumps(snap.get('indicators', {}), ensure_ascii=False, indent=2)}\n\n"
            )

    sys_msg = SYSTEM_PROMPT + (INTENT_SYSTEM_ADDENDUM.get(intent) or "")
    user_block = (
        f"## 사용자 상태\n{user_ctx}\n\n"
        f"{pre_tool_block}"
        f"{ecos_block}"
        f"## 인용 가능한 문서\n{_format_passages(passages)}\n\n"
        f"## 사용자 질문\n{question}"
    )

    messages = [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": user_block},
    ]

    tools = INTENT_TO_TOOLS.get(intent, [])

    resp = llm.chat(messages, tools=tools or None, temperature=0.2)
    msg = resp.get("message", {})

    for _ in range(2):
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            break
        messages.append({"role": "assistant", "content": msg.get("content", ""), "tool_calls": tool_calls})
        for tc in tool_calls:
            fn = tc.get("function", {})
            name = fn.get("name", "")
            args_raw = fn.get("arguments", {})
            if isinstance(args_raw, str):
                try:
                    args = json.loads(args_raw)
                except Exception:
                    args = {}
            else:
                args = args_raw or {}
            tool_text, log_entry = _exec_tool_call(name, args, session)
            tool_log.append(log_entry)
            messages.append({"role": "tool", "name": name, "content": tool_text})
        resp = llm.chat(messages, tools=tools or None, temperature=0.2)
        msg = resp.get("message", {})

    final_text = msg.get("content", "").strip()
    if not final_text:
        final_text = "(모델이 빈 응답을 반환했습니다.)"

    return AgentResponse(
        answer=final_text,
        intent=intent,
        citations=citations,
        tool_calls=tool_log,
        raw_messages=messages,
        retrieved_passages=passages,
    )