"""세액공제 계산기 Tool (2026년 기준 단순화).

주의:
- 연금저축 한도 600만 / IRP 합산 한도 900만.
- 공제율은 총급여 5,500만 이하 (또는 종합소득 4,500만 이하) 16.5%, 초과 13.2%.
- 본 계산은 세액공제 단독 적용한 추정치 (홈택스 모의계산기 대체 X).
"""
from __future__ import annotations

# 2026 기준 상수 (개정 시 갱신)
PENSION_LIMIT = 6_000_000          # 연금저축 단독 한도
COMBINED_LIMIT = 9_000_000         # 연금저축 + IRP 합산 한도
LOW_INCOME_THRESHOLD = 55_000_000  # 총급여 5,500만 이하 → 16.5%
LOW_RATE = 0.165
HIGH_RATE = 0.132

# ISA 비과세 한도
ISA_GENERAL_NONTAX = 2_000_000     # 일반형
ISA_LOW_NONTAX = 4_000_000         # 서민형 (총급여 5,000만 이하 등)
ISA_LOW_INCOME = 50_000_000
ISA_RATE_OVER_LIMIT = 0.099        # 한도 초과분 분리과세
GENERAL_FINANCIAL_TAX = 0.154


def tax_saving_calculator(
    annual_salary: int,
    pension_savings: int = 0,
    irp_contrib: int = 0,
    isa_contrib: int = 0,
    isa_expected_return: int = 0,
) -> dict:
    """반환:
    {
      pension_savings: {납입액, 공제대상액, 적용율, 환급액},
      irp:             {납입액, 공제대상액(합산 기준), 적용율, 환급액},
      combined_total:  {납입합계, 공제대상 합계, 환급액 합계},
      isa:             {납입, 비과세한도, 비과세적용액, 과세적용액, 절세효과},
      assumptions:     {적용된 공제율 기준 등},
    }
    """
    pension_savings = max(0, int(pension_savings))
    irp_contrib = max(0, int(irp_contrib))
    isa_contrib = max(0, int(isa_contrib))
    isa_expected_return = max(0, int(isa_expected_return))

    rate = LOW_RATE if annual_salary <= LOW_INCOME_THRESHOLD else HIGH_RATE

    # 연금저축 단독: 최대 600만
    pension_eligible = min(pension_savings, PENSION_LIMIT)
    pension_refund = int(pension_eligible * rate)

    # 합산: 연금 + IRP 가 합쳐 900만까지
    combined_input = pension_savings + irp_contrib
    combined_eligible = min(combined_input, COMBINED_LIMIT)
    # IRP 단독 공제대상 = 합산 대상 - 이미 잡힌 연금저축
    irp_eligible = max(0, combined_eligible - pension_eligible)
    irp_refund = int(irp_eligible * rate)
    combined_refund = pension_refund + irp_refund

    # ISA 비과세
    isa_nontax_limit = ISA_LOW_NONTAX if annual_salary <= ISA_LOW_INCOME else ISA_GENERAL_NONTAX
    isa_nontax_applied = min(isa_expected_return, isa_nontax_limit)
    isa_over = max(0, isa_expected_return - isa_nontax_limit)
    isa_saving = int(isa_nontax_applied * GENERAL_FINANCIAL_TAX) + int(
        isa_over * (GENERAL_FINANCIAL_TAX - ISA_RATE_OVER_LIMIT)
    )

    return {
        "input": {
            "annual_salary": annual_salary,
            "pension_savings": pension_savings,
            "irp_contrib": irp_contrib,
            "isa_contrib": isa_contrib,
            "isa_expected_return": isa_expected_return,
        },
        "pension_savings": {
            "납입액": pension_savings,
            "공제대상액": pension_eligible,
            "적용율": rate,
            "환급액": pension_refund,
            "한도": PENSION_LIMIT,
        },
        "irp": {
            "납입액": irp_contrib,
            "공제대상액": irp_eligible,
            "적용율": rate,
            "환급액": irp_refund,
            "합산한도": COMBINED_LIMIT,
        },
        "combined_total": {
            "납입합계": combined_input,
            "공제대상합계": combined_eligible,
            "환급액합계": combined_refund,
        },
        "isa": {
            "납입액": isa_contrib,
            "비과세한도": isa_nontax_limit,
            "비과세적용수익": isa_nontax_applied,
            "초과수익_분리과세": isa_over,
            "절세효과추정": isa_saving,
            "type": "서민형" if annual_salary <= ISA_LOW_INCOME else "일반형",
        },
        "assumptions": {
            "공제율_기준": f"총급여 {LOW_INCOME_THRESHOLD/10000:.0f}만원 {'이하' if rate == LOW_RATE else '초과'} → {rate*100:.1f}%",
            "기준연도": 2026,
            "비고": "세액공제 단독 적용한 단순 추정치. 정확한 환급액은 홈택스 연말정산 모의계산기 참고.",
        },
    }


TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "tax_saving_calculator",
        "description": (
            "연봉·연금저축·IRP·ISA 납입액으로 세액공제 환급액과 ISA 절세효과를 계산한다. "
            "사용자가 '나 연봉 X만원인데 연금저축 얼마 넣으면 얼마 돌려받아?', "
            "'IRP 600 더 넣으면?' 같은 질문을 하면 호출한다."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "annual_salary": {"type": "integer", "description": "연 총급여 (원)"},
                "pension_savings": {"type": "integer", "description": "연금저축 연간 납입액 (원)", "default": 0},
                "irp_contrib": {"type": "integer", "description": "IRP 연간 납입액 (원)", "default": 0},
                "isa_contrib": {"type": "integer", "description": "ISA 연간 납입액 (원)", "default": 0},
                "isa_expected_return": {"type": "integer", "description": "ISA 예상 연간 수익 (원)", "default": 0},
            },
            "required": ["annual_salary"],
        },
    },
}
