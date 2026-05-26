# 사회초년생 재무 보조 에이전트 — 요구사항 명세서 & 프로젝트 프레임워크

- 과목: 빅데이터분석 (Final Project, Week 14–15)
- 팀: 현종민, 정진경, 김보라
- 문서 버전: v0.1 (2026-05-18 작성, 코드 착수 직전)
- 본 문서는 4-7 브레인스토밍(`사회초년생_소비_분석_및_저축절세_가이드_에이전트 2.pdf`)을
  기준으로 ① 교수님 피드백, ② 카톡 합의사항, ③ 로컬 LLM(Ollama) 전환을 반영하여 갱신한
  최신 사양이다. 충돌 시 본 문서가 우선한다.

---

## 0. 원안 대비 핵심 변경점 (Decision Log)

| # | 항목 | 원안(PDF) | 변경 | 근거 |
|---|---|---|---|---|
| D1 | LLM | OpenAI GPT-4o 또는 Gemini 1.5 Pro | **Ollama 로컬 모델** (`qwen2.5:32b` 메인, `qwen3:14b-q8_0` 폴백, 임베딩 `nomic-embed-text`) | 사용자 거래내역=민감정보. 외부 API 전송 회피 → 보안 강화 |
| D2 | 웹 API 사용 | ECOS API, 공공데이터포털 예금상품 API 호출 | **웹 API 호출 제외**. 대신 ECOS/예금상품 스냅샷을 사전에 받아 **로컬 정적 표(CSV/JSON)** 로 RAG·도구에서 사용 | 교수님 피드백: "웹기반 소스는 처리하기 힘들걸로 보여서 빼는 것을 추천" |
| D3 | 사용자 입력 | CSV 업로드 + 연봉 구간 + 질문 | **CSV 업로드 + 월급(원) + 급여일 + (선택)월 저축 목표** | 카톡 합의(현종민·정진경 동의). 분석 기간을 급여일 기준으로 명확히 한정 |
| D4 | UI | "간단한 웹 UI" | **Streamlit 2-탭 구조** ① 대시보드(자동 현황) ② 대화창(에이전트 Q&A) | 카톡 합의("기준 파일 올려서 현황파악 화면 → 그걸 기반으로 대화") |
| D5 | 데이터 분류 기준 | 컬럼 예시만 명시 | **카테고리 분류 기준표·소비 해석 기준표를 별도 산출물로 정의** (§7) | 교수님 피드백: "소비내역 카테고리 구분 명확한 기준 수립 필요", "최종발표 시 데이터 정리 기준 포함" |
| D6 | 외부 도구 ≥1개 | ECOS/예금 API + pandas | **로컬 함수형 Tool 3종**: ① `consumption_analyzer`(pandas) ② `tax_saving_calculator`(연금/IRP/ISA 한도·세액공제 계산) ③ `deposit_lookup`(정적 예금상품표 조회) — 모두 LLM에서 function-calling 으로 호출 | 강의 요구 "external tool ≥1" 충족 + 웹 API 회피 |
| D7 | 마이데이터 | 미언급 | **마이데이터 표준 거래내역 스키마를 참고**해 입력 CSV 정규화 단계 도입 | 교수님 피드백: "마이데이터를 참고해서 연구에 반영하는 것을 추천" |
| D8 | 팀 인원 | 3명 | 강의 슬라이드 "2 person/team No exception" 와 불일치 → **교수 확인 필요** | 강의 슬라이드 |

> **Open Question.** D8 인원 규정은 발표 전에 반드시 확인. 본 문서는 3인 분담 전제로 작성.

---

## 1. 프로젝트 개요 (Problem & Goal)

### 1.1 문제 정의
사회초년생은 ① 자신의 소비 습관을 객관적으로 파악하기 어렵고, ② 연금저축·IRP·ISA·세액공제
등 절세 개념이 낯설며, ③ 은행마다 거래내역 양식이 달라 데이터 정리 자체가 진입장벽이다.

### 1.2 목표
> **개인 재무정보를 외부로 내보내지 않고**, 업로드한 거래내역 CSV와 사용자가 입력한 월급·
> 급여일을 바탕으로 (a) 소비 패턴을 자동 진단하고, (b) 연금저축·IRP·ISA·세액공제 개념과
> 절세 한도를 쉬운 한국어로 설명하며, (c) 절약·저축 가이드를 근거 기반으로 제시하는
> **로컬 LLM 재무 보조 에이전트**를 구현한다.

### 1.3 범위 (Scope Control)

**포함**: 소비 분석, 예산·절약 가이드, 연금저축/IRP/ISA 설명, 연봉구간별 일반 절세 안내,
경제 용어 설명, 예금상품 예시 조회(정적 표).

**제외**: 종목 추천, 투자수익 예측, 실제 세금 정밀계산, 개인 맞춤 포트폴리오, 고위험 금융상품
추천, **실시간 외부 API 연동**.

---

## 2. 사용자 시나리오 (User Stories)

- **US-1**: 신입 직장인 A는 자기 카드내역 CSV(은행 양식)와 월급 290만원·급여일 25일을
  입력한다 → 대시보드에서 한 달 카테고리별 지출 비중을 즉시 본다.
- **US-2**: A는 대화창에서 "내가 식비 너무 많이 쓰는 것 같아?" 라고 묻는다 → 에이전트는
  본인 데이터(가장 큰 카테고리, 동연령대 일반 비중) 근거로 답한다.
- **US-3**: A는 "연금저축이랑 IRP 차이가 뭐야? 나 같은 사람한테 뭐가 나아?" 라고 묻는다
  → RAG 문서를 인용해 비교 설명 + 세액공제 한도 계산 결과 제시.
- **US-4**: A가 "다음 달에 50만원 저축하려면 뭘 줄여야 해?" 라고 묻는다 → 과소비 항목
  Top-3 + 줄이기 가이드 + 시뮬레이션.

---

## 3. 기능 요구사항 (Functional Requirements)

| ID | 기능 | 우선순위 | 비고 |
|---|---|---|---|
| FR-1 | CSV 업로드 (UTF-8/CP949 자동감지) | P0 | 마이데이터/은행양식 4종 이상 매핑 |
| FR-2 | 월급·급여일·(선택)저축목표 입력 폼 | P0 | 사이드바 |
| FR-3 | 거래내역 정규화 (스키마 변환, 결측 처리) | P0 | §7.1 표준 스키마 |
| FR-4 | 카테고리 자동 분류 (룰 + 임베딩 유사도 폴백) | P0 | §7.2 기준표 |
| FR-5 | 대시보드: 카테고리별 지출, 일별 추이, 과소비 Top-N, 저축 가능액 | P0 | matplotlib/plotly |
| FR-6 | 대화형 Q&A (RAG + Tool calling) | P0 | Ollama function calling |
| FR-7 | RAG 검색 (절약 가이드 / 연금·IRP·ISA / 용어집) | P0 | nomic-embed-text + Chroma/FAISS |
| FR-8 | Tool: 소비분석기 / 절세계산기 / 예금조회 | P0 | §8 |
| FR-9 | 답변 근거 표시 (인용 문서·계산 식·데이터 출처) | P0 | "근거성" 평가 지표 충족 |
| FR-10 | 평가 모드(10 QA 일괄 실행 → JSON 저장) | P1 | §10 |
| FR-11 | 채팅 히스토리 세션 유지 | P1 | Streamlit session_state |
| FR-12 | 입력 데이터 로컬 저장만, 외부 전송 없음 명시 | P0 | 비기능 요구 NFR-1 과 연동 |

---

## 4. 비기능 요구사항 (Non-Functional Requirements)

- **NFR-1 (보안/프라이버시)**: 모든 LLM 추론은 로컬 Ollama 서버(`http://localhost:11434`)
  로 수행. 거래내역·월급·QA 로그는 외부 네트워크로 전송 금지. 데모용 가상 데이터만 git 에
  포함, 실제 데이터는 `.gitignore`.
- **NFR-2 (성능)**: 단일 질문 응답 ≤ 30초 (qwen2.5:32b 기준, M-series Mac 가정). RAG
  검색 ≤ 1초. CSV 100행 분석 ≤ 2초.
- **NFR-3 (재현성)**: 동일 CSV·동일 질문·temperature=0 시 카테고리 분류·수치 분석 결과는
  결정적. LLM 답변 표현은 비결정적이어도 인용·수치는 동일.
- **NFR-4 (사용성)**: 비전공자(사회초년생) 기준 가독성. 전문용어는 첫 등장 시 1줄 설명.
- **NFR-5 (확장성)**: 은행양식 매퍼는 YAML 1개 추가로 새 양식 지원.

---

## 5. 시스템 아키텍처

```
┌─────────────────── Streamlit Web UI ────────────────────┐
│  [사이드바] CSV 업로드 · 월급 · 급여일 · 저축목표 입력  │
│  ┌───────────── Tab 1: 대시보드 ─────────────┐          │
│  │ 카테고리 도넛 · 일별 추이 · 과소비 Top-3   │          │
│  │ 저축 가능액 · 예산 대비 사용률             │          │
│  └─────────────────────────────────────────────┘        │
│  ┌───────────── Tab 2: 대화창 ───────────────┐          │
│  │ 사용자 질문 → 에이전트 답변 (근거 인용)    │          │
│  └─────────────────────────────────────────────┘        │
└────────────────────────┬────────────────────────────────┘
                         │
              ┌──────────▼───────────┐
              │  Agent Orchestrator   │  ← LangChain or 직접 구현
              │  (의도분류 → 도구·RAG │
              │   선택 → 답변합성)    │
              └──┬───────┬─────────┬──┘
       ┌─────────┘       │         └───────────┐
       ▼                 ▼                     ▼
┌──────────────┐  ┌──────────────┐  ┌─────────────────────┐
│ Local LLM    │  │ RAG          │  │ Tools (function     │
│ (Ollama)     │  │ Vector Store │  │  calling)            │
│ qwen2.5:32b  │  │ Chroma/FAISS │  │ • consumption_analyzer
│ +임베딩       │  │ + 절약가이드  │  │ • tax_saving_calc   │
│ nomic-embed  │  │ + 연금/IRP/ISA│  │ • deposit_lookup    │
│  -text       │  │ + 용어집      │  │ (모두 로컬 함수)     │
└──────────────┘  └──────────────┘  └─────────────────────┘
       │                                       │
       └────────── 모두 localhost 내 처리 ─────┘
                  외부 네트워크 호출 0회
```

### 5.1 Orchestration 흐름
1. 사용자 입력(질문 + (선택)CSV 갱신) → 의도 분류 프롬프트로 다음 4종 분기
   `consumption_qa` / `saving_advice` / `tax_explain` / `term_explain`
2. 분기에 따라 (i) 적절한 Tool 호출, (ii) RAG 상위 k=4 문서 검색
3. 시스템 프롬프트 + 도구결과 + 검색문서 + 사용자질문 → LLM 답변 생성
4. 답변 + 인용 출처 + 사용 도구 메타데이터를 함께 UI 에 표시

---

## 6. 기술 스택

| 영역 | 선택 | 비고 |
|---|---|---|
| 언어 | Python 3.11+ | |
| LLM 런타임 | Ollama (이미 설치됨) | `qwen2.5:32b` 메인, `qwen3:14b-q8_0` 폴백 |
| 임베딩 | `nomic-embed-text` | 한국어 성능 점검 후 필요 시 `bge-m3` 추가 |
| 에이전트/RAG | LangChain 또는 LlamaIndex (택1) — **권장: LangChain** (function-calling 예제 풍부) | |
| 벡터스토어 | Chroma (로컬 파일) | |
| 데이터 | pandas, pyarrow | |
| UI | Streamlit | 2-탭, 사이드바 입력 |
| 차트 | plotly | 대시보드 인터랙티브 |
| 평가 | 자체 스크립트 + JSON 저장 | §10 |

---

## 7. 데이터 명세

### 7.1 거래내역 표준 스키마 (정규화 후)
| 컬럼 | 타입 | 설명 | 필수 |
|---|---|---|---|
| `tx_date` | date (YYYY-MM-DD) | 거래일 | Y |
| `merchant` | str | 사용처(가맹점명) | Y |
| `amount` | int (KRW) | 금액 (지출 +, 입금 −) | Y |
| `raw_category` | str | 은행 원본 카테고리(있으면) | N |
| `category` | enum | 표준화된 카테고리(§7.2) | Y (자동 채움) |
| `tx_type` | enum {`card`,`transfer`,`auto_debit`,`other`} | 결제수단 | Y |
| `memo` | str | 은행 메모 | N |

**입력 매퍼**: `data/mappers/{bank}.yaml` 로 은행양식→표준스키마 매핑. 최소 지원
양식 4종(우선순위 순): ① 마이데이터 표준(CSV/JSON), ② 신한카드, ③ KB국민카드,
④ 토스뱅크. 외 양식은 컬럼 헤더 LLM 추론 폴백.

### 7.2 카테고리 분류 기준표 (`data/category_rules.yaml`)

표준 카테고리(11개): `식비`, `카페/간식`, `교통`, `주거/공과금`, `통신`, `쇼핑`,
`문화/여가`, `의료/건강`, `교육/자기계발`, `경조사/기타지출`, `저축/투자`.

분류 우선순위:
1. **키워드 룰** (가맹점명 정규식, 최우선) — 예) `스타벅스|투썸|메가커피` → `카페/간식`
2. **MCC/카테고리 코드 매핑** (마이데이터 제공 시)
3. **임베딩 유사도** (위 둘 모두 실패 시 — nomic-embed 로 카테고리 라벨 텍스트와 유사도 측정, 임계값 0.6)
4. **미분류** → `경조사/기타지출` + UI 에 "검토 필요" 플래그

기준표 자체는 v0.1 초안을 `data/category_rules.yaml` 에 작성 후 팀 리뷰로 v1 확정 →
**최종 발표 슬라이드에 그대로 첨부** (교수님 요구사항).

### 7.3 소비 해석 기준표 (`data/consumption_benchmarks.yaml`)

월급(세후) 대비 권장 비중을 카테고리별로 정의. 출처는 **객관적 수치 자료** 인용 필수
(정진경 담당: 금융감독원 가계금융복지조사, 통계청 가계동향조사, 한국은행 가계소비
보고서 등). 예:

```yaml
# 사회초년생(20대 후반~30대 초반, 월급 250–350만원대) 기준
식비:           {권장: 0.13, 경고: 0.18, 출처: "통계청 2025 가계동향"}
카페/간식:      {권장: 0.03, 경고: 0.06, 출처: "..."}
주거/공과금:    {권장: 0.25, 경고: 0.35, 출처: "..."}
...
```

대시보드/에이전트 답변에서 "권장 대비 +N%p 초과" 같이 정량 비교에 사용.

### 7.4 RAG 문서 (≥10 페이지)
- `data/rag_docs/saving_guide.md` (절약·예산관리 가이드, ≥5p) — **김보라**
- `data/rag_docs/tax_saving.md` (연금저축·IRP·ISA·세액공제, ≥5p) — **김보라**
- `data/rag_docs/economic_terms.md` (경제 용어집, 50개 이상) — **김보라**

출처: 한국은행 경제교육, 금융감독원 e-금융교육센터, 국세청 홈페이지. **모두 요약·재작성하고
원문 URL을 각 섹션 말미에 표기**.

### 7.5 정적 참조 표 (구 웹 API 대체)
- `data/static/ecos_snapshot.json` — 기준금리/CPI 최근 6개월 스냅샷(수동 입력, 발표 시점
  데이터로 갱신)
- `data/static/deposit_products.csv` — 예금/적금 상품 20행+ (상품명, 은행, 금리,
  가입조건, 우대조건). 출처 명시.

---

## 8. 외부 도구 명세 (Tool Specs)

모두 로컬 Python 함수. LLM 의 function-calling 으로 호출.

### 8.1 `consumption_analyzer`
```python
def consumption_analyzer(
    csv_path: str,
    salary: int,
    salary_day: int,
    period_months: int = 1,
) -> dict:
    """반환:
    {
      "period": "2026-04-25 ~ 2026-05-24",
      "total_spend": int,
      "by_category": {cat: {amount, ratio, vs_benchmark}, ...},
      "top_overspend": [ {category, amount, ratio, gap_pp}, ... ],
      "savable": int  # 권장비중 적용 시 추가 절약 가능액
    }
    """
```

### 8.2 `tax_saving_calculator`
```python
def tax_saving_calculator(
    annual_salary: int,
    pension_savings: int = 0,
    irp_contrib: int = 0,
    isa_contrib: int = 0,
) -> dict:
    """연봉구간별 세액공제율 적용, 한도(연금 600만, IRP 합산 900만,
    ISA 연 2000만) 검증, 절세효과(만원) 추정.
    근거: 국세청 2025 세법 (코드 내 상수로 명시)."""
```

### 8.3 `deposit_lookup`
```python
def deposit_lookup(
    product_type: str = "all",  # 정기예금/적금/파킹통장
    min_rate: float = 0.0,
    duration_months: int | None = None,
) -> list[dict]:
    """static/deposit_products.csv 필터링."""
```

> 강의 요구 "external tool ≥ 1" 은 위 3종 중 어느 것이라도 충족. 발표 시
> `consumption_analyzer` 를 메인 도구로 시연.

---

## 9. UI 명세

### 9.1 사이드바 (공통)
- 파일 업로더 (CSV, 다중 선택 허용 → 합산)
- "은행 양식 선택" (자동/마이데이터/신한/KB/토스/기타)
- 숫자 입력: 월급(원), 급여일(1–31), (선택) 월 저축 목표(원)
- 분석 기간: 급여일 기준 최근 N개월 (기본 1)
- "분석 시작" 버튼

### 9.2 Tab 1: 대시보드
1. 요약 카드: 총지출, 저축 가능액, 예산 대비 사용률
2. 카테고리 도넛 + 권장 비중 비교 바
3. 일별 지출 라인 차트
4. 과소비 Top-3 테이블 (카테고리·금액·권장 대비 초과)
5. "검토 필요" 미분류 거래 목록 (사용자가 카테고리 수정 → 룰에 학습)

### 9.3 Tab 2: 대화창
- 채팅 입력창 + 응답 영역
- 응답 하단에 **출처 칩**: 사용한 도구·인용 문서명·근거 수치
- 우측 사이드 패널(접기 가능): 대시보드 요약 미니뷰(컨텍스트로 LLM 에 자동 주입)

---

## 10. 평가 계획 (Ground Truth 10쌍)

### 10.1 평가지표
| 지표 | 정의 | 측정 방법 |
|---|---|---|
| 정확성(Accuracy) | 수치 분석/계산 결과가 GT와 일치 | 수치는 자동 비교, 허용오차 ±1% |
| 근거성(Groundedness) | 답변에 인용 문서·도구결과 포함 비율 | 정규식으로 출처 표기 검출 |
| 가독성(Readability) | 비전공자 이해도 (1–5점) | 팀 3인 블라인드 평가 평균 |
| 일관성(Consistency) | 동일 질문 3회 시 핵심 수치·결론 동일 | temperature=0.2, 3회 실행 |

### 10.2 GT 질문 카테고리 분포 (총 10)
- 거래내역 분석 3개 (US-1, US-2, US-4 유형)
- 절약 가이드 2개
- 절세제도(연금/IRP/ISA) 3개
- 경제용어 2개

GT 정답은 `eval/ground_truth.json` 에 `{question, expected_facts, expected_sources, expected_tool}`
스키마로 작성. 평가 실행기 `eval/run_eval.py` 가 결과 JSON 산출.

---

## 11. 프로젝트 폴더 구조 (제안)

```
finance-agent/
├── app.py                          # Streamlit 진입점
├── agent/
│   ├── __init__.py
│   ├── orchestrator.py             # 의도분류 + 도구·RAG 선택
│   ├── prompts.py                  # 시스템 프롬프트, 분기 프롬프트
│   ├── llm.py                      # Ollama 클라이언트 래퍼
│   └── rag.py                      # Chroma 인덱싱 / 검색
├── tools/
│   ├── consumption.py              # consumption_analyzer
│   ├── tax.py                      # tax_saving_calculator
│   └── deposit.py                  # deposit_lookup
├── data/
│   ├── raw/                        # (gitignored) 실제 업로드 CSV
│   ├── samples/                    # 가상 거래내역 CSV (≥50행)
│   ├── mappers/                    # 은행양식 YAML
│   │   ├── mydata.yaml
│   │   ├── shinhan.yaml
│   │   ├── kb.yaml
│   │   └── toss.yaml
│   ├── category_rules.yaml
│   ├── consumption_benchmarks.yaml
│   ├── rag_docs/
│   │   ├── saving_guide.md
│   │   ├── tax_saving.md
│   │   └── economic_terms.md
│   └── static/
│       ├── ecos_snapshot.json
│       └── deposit_products.csv
├── eval/
│   ├── ground_truth.json
│   ├── run_eval.py
│   └── results/                    # 평가 출력
├── ui/
│   ├── dashboard.py
│   └── chat.py
├── docs/
│   ├── REQUIREMENTS.md             # ← 본 문서
│   ├── ARCHITECTURE.md             # 다이어그램 별도
│   ├── DATA_STANDARDS.md           # §7 발췌 (발표용)
│   └── final_report/               # 10페이지 미만 최종보고서
├── tests/
├── requirements.txt
├── .gitignore                      # data/raw/, *.csv 사용자 데이터
└── README.md
```

---

## 12. 역할 분담 (PDF §6 확정)

| 담당 | 영역 | 주요 산출물 |
|---|---|---|
| **현종민** | 데이터·도구 | 거래내역 가상 CSV(≥50행, 4은행양식), 매퍼 YAML, `consumption_analyzer`, 대시보드 차트 |
| **정진경** | 분류·벤치마크·평가 | `category_rules.yaml`, `consumption_benchmarks.yaml` (객관 수치 출처 포함), 평가 스크립트, GT 10쌍 작성 보조, 카드 데이터 추가 수집 가능성 확인 |
| **김보라** | RAG·에이전트·발표 | `rag_docs/*` 3종 작성, `tax_saving_calculator`, 시스템 프롬프트 설계, Streamlit 통합, 발표 슬라이드 |

> 통합 책임자(코드 리뷰 최종 머지) = **김보라**. `main` 직접 푸시 금지, PR 리뷰 1인.

---

## 13. 일정 (역산, 발표 = Week 14 / 보고서 = Week 15)

| 일자 | 마일스톤 |
|---|---|
| **D+0 (2026-05-18, 오늘)** | 본 요구사항 확정, 폴더 구조 생성 |
| D+1 | 가상 CSV 50행+ 생성, 매퍼 YAML 2종, 카테고리 룰 v0.1, app.py 골격, Ollama 연결 확인 |
| D+3 | 대시보드 1탭 동작, consumption_analyzer 완성 |
| D+5 | RAG 인덱싱, 챗 탭 동작 (단일 도구 + RAG) |
| D+7 | tax_saving_calculator, deposit_lookup 통합 |
| D+9 | GT 10쌍 작성, 평가 1차 실행 |
| D+11 | UI 마감, 데모 시나리오 리허설, 슬라이드 초안 |
| D+13 | 발표 리허설, 슬라이드 최종 (15p, 데모 영상 포함) |
| **Week 14** | **기말 발표 (데모 중심, 15슬라이드)** |
| **Week 15** | 최종 보고서 ≤10p, 소스코드 깃허브 제출 |

---

## 14. 리스크 및 가정

| ID | 리스크 | 영향 | 대응 |
|---|---|---|---|
| R1 | qwen2.5:32b 추론 속도 (M-series 메모리 부족) | 데모 응답 지연 | qwen3:14b 폴백 스위치, 사전 응답 캐싱, 데모는 사전녹화 영상 권장(강의 슬라이드도 "video demo or live demo" 허용) |
| R2 | 한국어 function-calling 안정성 | 도구 호출 실패 | 도구 호출 실패 시 텍스트 답변으로 graceful fallback, 시스템프롬프트에 도구 호출 예시 few-shot |
| R3 | 카테고리 자동분류 정확도 부족 | 분석 결과 신뢰도 ↓ | 룰 우선 + 임베딩 폴백 + UI 수동 보정 + 미분류 비율 평가지표화 |
| R4 | RAG 문서 출처 신뢰성 | 근거성 평가 감점 | 모든 RAG 문서 섹션 말미 URL 표기, 공식 기관 자료만 인용 |
| R5 | 팀 인원 3명 → 강의 규정 2명 (D8) | 평가 불이익 | 발표 전 교수 확인 필수 |
| R6 | 실제 카드데이터 확보 실패 (정진경 확인 중) | 가상데이터만 사용 | 가상 CSV의 현실성을 카테고리 분포·금액대를 통계청 평균에 맞춰 보정 |
| R7 | 마이데이터 표준 스키마 학습 비용 | 일정 지연 | v0.1 은 자체 표준 스키마로 진행, 마이데이터 매퍼는 D+5 이후 추가 |

---

## 15. 발표 슬라이드(15p) 골격 메모

1. 문제·목표 (1)
2. 사용자 시나리오 (1)
3. 시스템 아키텍처 다이어그램 (1)
4. **데이터 정리 기준** — 카테고리 분류표 / 소비 해석 기준표 (2) ← 교수님 강조
5. RAG 문서·근거 (1)
6. 도구 3종 (1)
7. **라이브 또는 영상 데모** (3–4) ← 슬라이드 핵심
8. 평가 결과 (1)
9. 한계·실패사례·완화방안 (1)
10. 기여·향후과제·역할 (1)

---

## 16. 다음 액션 (코드 착수 직전 체크리스트)

- [ ] 본 문서 팀 공유 → 승인
- [ ] `requirements.txt` 작성 (streamlit, langchain, langchain-ollama, chromadb, pandas, plotly, pyyaml, pydantic)
- [ ] `ollama run qwen2.5:32b` 첫 호출 응답속도 측정
- [ ] D+1 작업 분기 (3명 병렬): 가상 CSV / 매퍼 / 카테고리 룰 / app 골격
