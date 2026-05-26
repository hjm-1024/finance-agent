# 사회초년생 재무 보조 에이전트 (Finance Agent)

빅데이터분석 기말 프로젝트 — 현종민·정진경·김보라

## 개요
거래내역 CSV·월급·급여일을 입력하면 **로컬 LLM(Ollama)** 이 소비를 분석하고,
연금저축·IRP·ISA 등 절세 개념을 쉬운 한국어로 설명하는 재무 보조 에이전트.
**모든 추론은 localhost 에서 수행 — 거래내역이 외부로 전송되지 않음.**

자세한 사양은 [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md).

## 빠른 시작

```bash
# 1. Python 환경
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Ollama 모델 준비 (이미 받았으면 skip)
ollama pull qwen2.5:32b           # 메인 모델
ollama pull nomic-embed-text      # 임베딩
# (선택) ollama pull qwen3:14b-q8_0  # 폴백 (속도 우선)

# 3. RAG 인덱스 구축 (최초 1회 + 문서 갱신 시)
python -m agent.rag --build

# 4. 앱 실행
streamlit run app.py
```

## 폴더 구조
```
agent/      LLM·RAG·오케스트레이션
tools/      function-calling 도구 (소비분석, 절세계산, 예금조회)
data/
  samples/    가상 거래내역 CSV (≥60행)
  mappers/    은행양식 → 표준스키마 매핑 (YAML)
  rag_docs/   절약·절세·용어 가이드 (Markdown)
  static/     예금상품·기준금리 정적 표
  raw/        사용자 실제 업로드 (gitignored)
eval/       평가 GT 10쌍 + 평가 스크립트
ui/         Streamlit 화면 (대시보드 / 챗)
```

## 평가 실행
```bash
python -m eval.run_eval
# → eval/results/<timestamp>.json
```
