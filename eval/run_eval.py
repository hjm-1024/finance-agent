"""평가 실행기 — GT 질문을 에이전트에 던지고 5지표 자동 채점.

5 Metrics (이미지 기준):
- faithfulness       : 답변의 근거가 인용 문서/도구에 있는지 (has citations or tools)
- answer_relevancy   : 질문↔답변 임베딩 코사인 유사도 (bge-m3)
- context_precision  : 검색된 passages 중 실제 인용된 출처 비율
- context_recall     : expected_sources 중 실제 검색·인용된 비율
- answer_correctness : 0.75 * 키워드 적중률 + 0.25 * 답변↔예상키워드 의미 유사도

출력: eval/results/<timestamp>.json
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from agent.data_pipeline import load_and_prepare
from agent.llm import embed
from agent.orchestrator import answer as agent_answer
from tools.consumption import analyze_dataframe

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GT_PATH = PROJECT_ROOT / "eval" / "ground_truth.json"
RESULTS_DIR = PROJECT_ROOT / "eval" / "results"


def _cosine(a: list[float], b: list[float]) -> float:
    va, vb = np.array(a), np.array(b)
    denom = np.linalg.norm(va) * np.linalg.norm(vb)
    return float(np.dot(va, vb) / denom) if denom > 1e-9 else 0.0


def _build_session(fixture: dict) -> dict:
    csv_path = PROJECT_ROOT / fixture["csv"]
    df = load_and_prepare(
        csv_path,
        salary_day=fixture["salary_day"],
        months=fixture.get("months", 1),
    )
    analysis = analyze_dataframe(df, salary=fixture["salary"])
    return {
        "df": df,
        "salary": fixture["salary"],
        "salary_day": fixture["salary_day"],
        "analysis": analysis,
    }


def _score_item(item: dict, response) -> dict:
    text = response.answer
    question = item["question"]
    expected_facts = item.get("expected_facts", [])
    expected_sources = set(item.get("expected_sources") or [])

    # ── 1. Faithfulness ──────────────────────────────────────────────
    # 인용 문서 또는 도구 호출이 있으면 근거 있음
    faithfulness = 1.0 if (response.citations or response.tool_calls) else 0.0

    # ── 2. Answer Relevancy ──────────────────────────────────────────
    # 질문과 답변의 임베딩 코사인 유사도
    try:
        q_emb, a_emb = embed([question, text])
        answer_relevancy = round(_cosine(q_emb, a_emb), 4)
    except Exception:
        answer_relevancy = None

    # ── 3. Context Precision ─────────────────────────────────────────
    # (검색된 passages 중 실제 인용된 source가 몇 개인지) / 전체 검색 수
    retrieved = response.retrieved_passages or []
    cited_sources = {c["source"] for c in response.citations}
    if retrieved:
        cited_in_retrieved = sum(
            1 for p in retrieved if p.get("source") in cited_sources
        )
        context_precision = round(cited_in_retrieved / len(retrieved), 4)
    else:
        context_precision = None

    # ── 4. Context Recall ────────────────────────────────────────────
    # expected_sources 중 실제 인용된 sources 비율
    if expected_sources:
        hit = expected_sources & cited_sources
        context_recall = round(len(hit) / len(expected_sources), 4)
    else:
        context_recall = None

    # ── 5. Answer Correctness ────────────────────────────────────────
    # 0.75 * keyword_accuracy + 0.25 * semantic_sim(answer, joined_facts)
    facts_hit = [f for f in expected_facts if f in text]
    keyword_acc = len(facts_hit) / max(1, len(expected_facts))
    if expected_facts:
        try:
            facts_str = " ".join(expected_facts)
            f_emb, a_emb2 = embed([facts_str, text])
            sem_sim = _cosine(f_emb, a_emb2)
        except Exception:
            sem_sim = 0.0
        answer_correctness = round(0.75 * keyword_acc + 0.25 * sem_sim, 4)
    else:
        answer_correctness = round(keyword_acc, 4)

    # ── tool / source match (기존 지표 유지) ─────────────────────────
    tool_names = [t["name"] for t in response.tool_calls]
    expected_tool = item.get("expected_tool")
    tool_match = (expected_tool in tool_names) if expected_tool is not None else None

    return {
        "id": item["id"],
        "intent": response.intent,
        # 5 metrics
        "faithfulness": faithfulness,
        "answer_relevancy": answer_relevancy,
        "context_precision": context_precision,
        "context_recall": context_recall,
        "answer_correctness": answer_correctness,
        # detail
        "facts_hit": facts_hit,
        "facts_missed": [f for f in expected_facts if f not in facts_hit],
        "tool_match": tool_match,
        "tools_called": tool_names,
        "citations": [f"{c['source']}/{c['heading']}" for c in response.citations],
        "retrieved_sources": [p.get("source") for p in retrieved],
        "answer_preview": text[:200],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--ids", nargs="*", help="특정 Q ID만 실행 (예: Q1 Q9)")
    args = parser.parse_args()

    gt = json.loads(GT_PATH.read_text(encoding="utf-8"))
    session = _build_session(gt["fixture"])
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    items = gt["items"]
    if args.ids:
        items = [it for it in items if it["id"] in args.ids]

    started = time.time()
    per_item: list[dict] = []

    for item in items:
        runs: list[dict] = []
        for r in range(args.runs):
            t0 = time.time()
            resp = agent_answer(item["question"], session=session)
            dur = time.time() - t0
            row = _score_item(item, resp)
            row["latency_sec"] = round(dur, 2)
            runs.append(row)
            print(
                f"[{item['id']}] "
                f"faith={row['faithfulness']:.2f} "
                f"rel={row['answer_relevancy'] or '-':.3f} "
                f"prec={row['context_precision'] or '-'} "
                f"rec={row['context_recall'] or '-'} "
                f"corr={row['answer_correctness']:.3f} "
                f"({dur:.1f}s)"
            )
        per_item.append({"item": item, "runs": runs})

    def _avg(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 4) if xs else None

    all_runs = [r for it in per_item for r in it["runs"]]
    overall = {
        "faithfulness":       _avg([r["faithfulness"]       for r in all_runs]),
        "answer_relevancy":   _avg([r["answer_relevancy"]   for r in all_runs]),
        "context_precision":  _avg([r["context_precision"]  for r in all_runs]),
        "context_recall":     _avg([r["context_recall"]     for r in all_runs]),
        "answer_correctness": _avg([r["answer_correctness"] for r in all_runs]),
        "tool_match_rate":    _avg([
            1.0 if r["tool_match"] else 0.0
            for r in all_runs if r["tool_match"] is not None
        ]),
        "avg_latency_sec":    _avg([r["latency_sec"] for r in all_runs]),
        "total_runtime_sec":  round(time.time() - started, 1),
    }

    payload = {
        "ran_at": datetime.now().isoformat(timespec="seconds"),
        "runs_per_item": args.runs,
        "overall": overall,
        "items": per_item,
    }
    out_path = RESULTS_DIR / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== 종합 ===")
    print(json.dumps(overall, ensure_ascii=False, indent=2))
    print(f"\n결과: {out_path}")


if __name__ == "__main__":
    main()
