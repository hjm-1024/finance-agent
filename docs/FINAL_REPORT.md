# 사회초년생 재무 보조 에이전트 — 최종 보고서

**과목**: 빅데이터분석 기말 프로젝트  
**팀원**: 현종민 · 정진경 · 김보라  
**제출일**: 2026년 5월

---

## 1. 프로젝트 개요

### 목적
- 사회초년생(20대 직장인)이 자신의 소비 패턴을 객관적으로 파악하고, 절세 제도(연금저축·IRP·ISA)와 경제 용어를 쉽게 이해하도록 돕는 AI 재무 보조 에이전트 구현
- **핵심 설계 원칙**: 사용자의 거래내역(민감 개인정보)을 외부 서버로 전송하지 않고 로컬 환경에서만 처리

### 문제 정의
- 사회초년생은 본인 소비 습관을 카테고리별로 분석하기 어려움
- 연금저축·IRP·ISA 등 절세 제도 개념이 낯설어 활용 못 하는 경우가 많음
- 은행마다 거래내역 CSV 양식이 달라 데이터 정리 자체가 진입장벽

---

## 2. 시스템 아키텍처

```
사용자 입력 (CSV + 월급 + 급여일)
        │
        ▼
  Streamlit Web UI
  ┌─────────────┬──────────────┐
  │ Tab 1       │ Tab 2        │
  │ 대시보드     │ 대화형 Q&A   │
  │ (소비 현황) │ (에이전트)   │
  └─────────────┴──────┬───────┘
                       │
               Orchestrator
               (의도 분류 → 4종)
          ┌────────────┼────────────┐
          ▼            ▼            ▼
       Local LLM     RAG          Tools
      (Ollama)    (Chroma DB)  (로컬 함수)
```

### 처리 흐름
1. 사용자 질문이 들어오면 **의도 분류기**가 4종 중 하나로 분류
   - `consumption_qa`: 본인 거래내역 분석 질문
   - `saving_advice`: 절약·예산 가이드 질문
   - `tax_explain`: 연금저축·IRP·ISA·세액공제 질문
   - `term_explain`: 경제·금융 용어 설명 질문
2. 분류 결과에 따라 적합한 **RAG 문서**를 벡터 DB에서 검색 (최대 7개 청크)
3. 필요 시 **Function Calling**으로 로컬 계산 도구 호출
4. LLM이 검색 결과 + 도구 결과 + 사용자 질문을 종합해 근거 기반 답변 생성
5. 답변과 함께 **인용 출처**를 UI에 표시

---

## 3. 사용 모델 및 환경

### LLM (언어 모델)
| 구분 | 모델명 | 역할 |
|---|---|---|
| 추론 모델 | `qwen3:14b-q4_K_M` | 질문 의도 분류, 답변 생성, Function Calling |
| 임베딩 모델 | `bge-m3` | 문서·질문 벡터화 (RAG 검색용) |

- 모두 **Ollama** 런타임 위에서 로컬 실행 (`http://localhost:11434`)
- 외부 API 호출 없음 — 거래내역이 인터넷으로 나가지 않음

### 개발 환경
| 항목 | 사양 |
|---|---|
| Python | 3.11 |
| 주요 라이브러리 | `streamlit`, `ollama`, `chromadb`, `pandas`, `langchain-text-splitters`, `pypdf`, `python-docx`, `openpyxl`, `plotly` |
| 벡터 DB | ChromaDB (로컬 파일, `.chroma/` 폴더) |
| UI | Streamlit (웹 브라우저에서 동작) |

---

## 4. 주요 기능

### 4-1. 거래내역 자동 분류
- 은행마다 다른 CSV 양식을 **표준 스키마**로 자동 변환 (`data/mappers/`)
- 가맹점명 키워드 규칙으로 11개 카테고리 자동 분류
  - 식비 / 카페·간식 / 교통 / 주거·공과금 / 통신 / 쇼핑 / 문화·여가 / 의료·건강 / 교육·자기계발 / 경조사·기타 / 저축·투자
- 규칙으로 분류 못 한 경우: bge-m3 임베딩 유사도로 폴백

### 4-2. 소비 대시보드 (Tab 1)
- 카테고리별 지출 금액 및 월급 대비 비율 시각화
- **권장 비율 기준표** (`consumption_benchmark_v1.1.xlsx`)와 비교해 과소비 항목 자동 감지
- 추가 저축 가능 금액 추정

### 4-3. 대화형 Q&A (Tab 2)
- RAG(Retrieval-Augmented Generation): 질문과 관련된 문서 청크를 찾아 LLM에게 근거로 제공
- Function Calling: 수치 계산이 필요한 경우 로컬 함수를 직접 호출해 정확한 수치 산출
- 모든 답변 끝에 `근거:` 섹션으로 **출처 명시**

### 4-4. 로컬 계산 도구 3종 (Function Calling)

| 도구 | 기능 | 입력 예시 |
|---|---|---|
| `consumption_analyzer` | 거래 CSV 기반 소비 분석 | 월급 290만원, 급여일 25일 |
| `tax_saving_calculator` | 연금저축·IRP·ISA 세액공제 금액 계산 | 연봉 3500만원, 연금저축 600만원 |
| `deposit_lookup` | 정기예금·적금 상품 조회 | 기간 12개월, 최소 금리 3% |

---

## 5. RAG 문서 (사용 데이터)

### 5-1. 벡터 인덱스 현황
- 총 **1,170개 청크** (`finance_docs` 컬렉션)
- 청킹 방식: Markdown은 헤더 단위 분할, 그 외는 LangChain `RecursiveCharacterTextSplitter` (600자 / 80자 overlap)

### 5-2. 문서 목록

| 파일명 | 형식 | 청크 수 | 내용 |
|---|---|---|---|
| `economy_terms_800.pdf` | PDF | 1,016 | 한국은행 『경제금융용어 800선』 — 금융 용어 공식 정의 |
| `consumption_benchmark_v1.1.xlsx` | XLSX | 72 | 사회초년생 소비 해석 기준표 — 카테고리별 권장 비율 |
| `tax_guide_2026.docx` | DOCX | 28 | 2026년 기준 세금 가이드 — 연말정산·종합소득세 |
| `economic_terms.md` | MD | 26 | 사회초년생 맞춤 경제 용어집 (자체 작성) |
| `tax_saving.md` | MD | 15 | 연금저축·IRP·ISA·세액공제 가이드 (자체 작성) |
| `saving_guide.md` | MD | 13 | 절약·예산관리 가이드 — 50/30/20 룰 등 (자체 작성) |

### 5-3. 정적 참조 데이터

| 파일 | 내용 | 갱신 기준 |
|---|---|---|
| `data/static/ecos_snapshot.json` | 기준금리·CPI·예금금리·가계저축률 (한국은행 ECOS 기반) | 발표 시점 수동 갱신 |
| `data/static/deposit_products.csv` | 은행 예금·적금 상품 20종 (상품명·금리·조건) | 수동 관리 |

### 5-4. 가상 거래내역 샘플

| 파일 | 내용 |
|---|---|
| `data/samples/sample_mydata.csv` | 마이데이터 형식 60행 (4월 25일 ~ 5월 24일) |
| `data/samples/sample_shinhan.csv` | 신한카드 형식 60행 |

---

## 6. 의도 분류 및 문서 라우팅

질문 유형에 따라 검색할 문서를 다르게 지정해 **검색 정확도**를 높임

| 인텐트 | 주요 검색 문서 | 검색 청크 수 |
|---|---|---|
| `term_explain` | `economic_terms.md` 4개 + `economy_terms_800.pdf` 3개 | 최대 7 |
| `tax_explain` | `tax_guide_2026.docx` 4개 + `tax_saving.md` 2개 + `economic_terms.md` 1개 | 최대 7 |
| `saving_advice` | `saving_guide.md` 3개 + `consumption_benchmark_v1.1.xlsx` 2개 + `tax_saving.md` 1개 | 최대 7 |
| `consumption_qa` | `saving_guide.md` 3개 + `consumption_benchmark_v1.1.xlsx` 3개 | 최대 7 |

- 검색 결과는 bge-m3 코사인 유사도 점수 기준 **오름차순 정렬** 후 LLM에 전달
- Non-ASCII 파일명(한글)은 Chroma 필터 오류 발생 → 파일명을 영문으로 유지해 해결

---

## 7. 평가

### 7-1. Ground Truth 구성 (12쌍)

| 인텐트 | 질문 수 |
|---|---|
| `consumption_qa` (거래내역 분석) | 3 |
| `saving_advice` (절약 가이드) | 2 |
| `tax_explain` (절세 설명) | 4 |
| `term_explain` (용어 설명) | 3 |

### 7-2. 평가 지표 (5종)

| 지표 | 측정 방법 | 의미 |
|---|---|---|
| **Faithfulness** | 인용 문서 또는 도구 결과가 있으면 1.0 | 근거 없는 답변(환각) 비율 |
| **Answer Relevancy** | 질문·답변 bge-m3 임베딩 코사인 유사도 | 질문과 답변이 얼마나 관련 있는지 |
| **Context Precision** | 검색된 청크 중 실제 인용된 출처 비율 | 검색된 문서가 얼마나 유용했는지 |
| **Context Recall** | 기대 출처 중 실제 인용된 출처 비율 | 필요한 문서를 빠뜨리지 않았는지 |
| **Answer Correctness** | 키워드 정확도 × 0.75 + 의미 유사도 × 0.25 | 사실 정확도 + 의미적 일치도 |

### 7-3. 평가 실행
```bash
python -m eval.run_eval              # 전체 12문항
python -m eval.run_eval --ids Q9 Q11 # 특정 문항만
```

---

## 8. 폴더 구조

```
finance-agent/
├── app.py                    # Streamlit 진입점
├── agent/
│   ├── orchestrator.py       # 의도 분류 + RAG + Tool 호출 통합
│   ├── prompts.py            # 시스템 프롬프트 (인텐트별 지침 포함)
│   ├── rag.py                # ChromaDB 인덱싱 / 검색
│   ├── llm.py                # Ollama 클라이언트 래퍼
│   └── doc_loaders.py        # PDF·DOCX·XLSX·MD 텍스트 추출
├── tools/
│   ├── consumption.py        # consumption_analyzer
│   ├── tax.py                # tax_saving_calculator
│   └── deposit.py            # deposit_lookup
├── data/
│   ├── rag_docs/             # RAG용 문서 6종
│   ├── samples/              # 가상 거래내역 CSV
│   ├── static/               # ECOS 스냅샷, 예금상품표
│   ├── mappers/              # 은행양식 → 표준 스키마 YAML
│   ├── category_rules.yaml   # 카테고리 분류 규칙
│   └── consumption_benchmarks.yaml  # 소비 권장 비율
├── eval/
│   ├── ground_truth.json     # GT 12쌍
│   └── run_eval.py           # 5지표 자동 평가 스크립트
├── ui/
│   ├── dashboard.py          # Tab 1: 대시보드
│   └── chat.py               # Tab 2: 대화창
├── docs/
│   └── REQUIREMENTS.md       # 요구사항 명세
└── requirements.txt
```

---

## 9. 실행 방법

```bash
# 1. Python 환경 설정
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Ollama 모델 준비 (최초 1회)
ollama pull qwen3:14b-q4_K_M
ollama pull bge-m3

# 3. RAG 인덱스 빌드 (최초 1회, 문서 추가 시 재실행)
python -m agent.rag --build

# 4. 앱 실행
streamlit run app.py
```

---

## 10. 한계 및 향후 과제

### 한계
- LLM 추론 속도: qwen3:14b-q4_K_M 기준 답변 생성까지 10~30초 소요
- 세금 계산은 단순화된 추정치 (홈택스 정밀 계산 대체 불가)
- 실시간 금리·주가 정보 없음 (정적 스냅샷만 사용)
- 한글 파일명이 Chroma 필터에서 오작동 → 영문 파일명 유지 필요

### 향후 과제
- ECOS API 연동으로 실시간 경제지표 반영
- 사용자 피드백으로 카테고리 분류 규칙 자동 학습
- 30대·40대 맞춤 절세 전략 문서 추가
- 더 경량화된 모델(예: qwen3:7b)로 응답 속도 개선
