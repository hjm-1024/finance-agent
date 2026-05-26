"""거래내역 CSV 로드 → 표준 스키마 정규화 → 카테고리 자동분류.

표준 스키마(컬럼):
    tx_date     date    거래일
    merchant    str     사용처
    amount      int     KRW. 지출 음수, 입금 양수.
    raw_category str|NA 원본 카테고리
    category    str     표준 카테고리 (§7.2)
    tx_type     str     {card, transfer, auto_debit, deposit, other}
    memo        str|NA
    needs_review bool   미분류로 fallback 된 경우 True
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import chardet
import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
MAPPERS_DIR = DATA_DIR / "mappers"
CATEGORY_RULES = DATA_DIR / "category_rules.yaml"

_TX_TYPE_MAP = {
    "카드": "card",
    "승인": "card",
    "체크": "card",
    "이체": "transfer",
    "자동이체": "auto_debit",
    "입금": "deposit",
    "출금": "transfer",
}


@dataclass
class Mapper:
    name: str
    columns: dict
    amount_sign: str  # "signed" | "positive"
    date_format: str = "%Y-%m-%d"
    encoding_hint: str = "utf-8"


def list_mappers() -> dict[str, Mapper]:
    out: dict[str, Mapper] = {}
    for p in sorted(MAPPERS_DIR.glob("*.yaml")):
        cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
        out[cfg["name"]] = Mapper(
            name=cfg["name"],
            columns=cfg["columns"],
            amount_sign=cfg.get("amount_sign", "signed"),
            date_format=cfg.get("date_format", "%Y-%m-%d"),
            encoding_hint=cfg.get("encoding_hint", "utf-8"),
        )
    return out


def detect_encoding(path: Path) -> str:
    raw = path.read_bytes()[:4096]
    guess = chardet.detect(raw)
    enc = (guess.get("encoding") or "utf-8").lower()
    # chardet 가 ascii 로 잡아도 한국어가 섞이면 utf-8 로
    if enc in ("ascii",):
        enc = "utf-8"
    return enc


def auto_detect_mapper(path: Path) -> Mapper:
    """헤더만 읽어 컬럼 이름으로 매퍼를 추정."""
    enc = detect_encoding(path)
    header = pd.read_csv(path, nrows=0, encoding=enc).columns.tolist()
    mappers = list_mappers()
    best_name, best_score = None, -1
    for name, m in mappers.items():
        targets = [v for v in m.columns.values() if v]
        score = sum(1 for t in targets if t in header)
        if score > best_score:
            best_score, best_name = score, name
    if best_name is None or best_score == 0:
        raise ValueError(f"매퍼를 찾지 못함. 헤더={header}")
    return mappers[best_name]


def load_transactions(path: str | Path, mapper_name: Optional[str] = None) -> pd.DataFrame:
    path = Path(path)
    mappers = list_mappers()
    mapper = mappers[mapper_name] if mapper_name and mapper_name in mappers else auto_detect_mapper(path)
    enc = detect_encoding(path)
    df = pd.read_csv(path, encoding=enc, dtype=str).fillna("")

    cols = mapper.columns
    out = pd.DataFrame()
    out["tx_date"] = pd.to_datetime(df[cols["tx_date"]], format=mapper.date_format, errors="coerce").dt.date
    out["merchant"] = df[cols["merchant"]].astype(str).str.strip()
    raw_amount = (
        df[cols["amount"]].astype(str).str.replace(",", "", regex=False).str.replace(" ", "", regex=False)
    )
    out["amount"] = pd.to_numeric(raw_amount, errors="coerce").fillna(0).astype(int)
    if mapper.amount_sign == "positive":
        # 모든 행이 지출 → 음수로 변환
        out["amount"] = -out["amount"].abs()
    out["raw_category"] = df[cols["raw_category"]] if cols.get("raw_category") else ""
    raw_tx_type = df[cols["tx_type"]] if cols.get("tx_type") else ""
    out["tx_type"] = raw_tx_type.map(lambda v: _TX_TYPE_MAP.get(str(v).strip(), "card" if v else "other"))
    out["memo"] = df[cols["memo"]] if cols.get("memo") else ""

    out = out.dropna(subset=["tx_date"]).reset_index(drop=True)
    out.attrs["mapper_used"] = mapper.name
    return out


# ----- 카테고리 분류 -----

def _compile_rules() -> tuple[list[tuple[str, re.Pattern]], dict[str, str]]:
    cfg = yaml.safe_load(CATEGORY_RULES.read_text(encoding="utf-8"))
    compiled: list[tuple[str, re.Pattern]] = []
    for rule in cfg.get("keyword_rules", []):
        cat = rule["category"]
        for pat in rule["patterns"]:
            compiled.append((cat, re.compile(pat, re.IGNORECASE)))
    raw_map: dict[str, str] = cfg.get("raw_category_map", {}) or {}
    return compiled, raw_map


def categorize(df: pd.DataFrame) -> pd.DataFrame:
    """규칙 기반 카테고리 분류 + 검토 플래그."""
    rules, raw_map = _compile_rules()
    cfg = yaml.safe_load(CATEGORY_RULES.read_text(encoding="utf-8"))
    default_cat = cfg.get("unmatched_default", "경조사/기타지출")

    categories: list[str] = []
    needs_review: list[bool] = []
    for _, row in df.iterrows():
        merchant = str(row.get("merchant", "")) or ""
        memo = str(row.get("memo", "")) or ""
        raw_cat = str(row.get("raw_category", "")).strip()
        text = f"{merchant} {memo}"
        cat = None
        # 입금/저축 우선 처리
        if row.get("tx_type") == "deposit" and row.get("amount", 0) > 0:
            cat = "저축/투자" if any(k in text for k in ("월급", "급여")) is False else "기타입금"
            # 월급은 분석 대상에서 제외하기 위해 별도 카테고리로
            if any(k in text for k in ("월급", "급여", "상여", "성과급")):
                cat = "수입"
        if cat is None:
            for c, pat in rules:
                if pat.search(text):
                    cat = c
                    break
        if cat is None and raw_cat:
            cat = raw_map.get(raw_cat)
        if cat is None:
            cat = default_cat
            needs_review.append(True)
        else:
            needs_review.append(False)
        categories.append(cat)

    df = df.copy()
    df["category"] = categories
    df["needs_review"] = needs_review
    return df


# ----- 분석 기간 슬라이싱 -----

def filter_by_pay_cycle(
    df: pd.DataFrame,
    salary_day: int,
    months: int = 1,
    reference: Optional[pd.Timestamp] = None,
) -> pd.DataFrame:
    """급여일 기준으로 직전 N개월 (예: 4/25 ~ 5/24) 구간 필터."""
    if df.empty:
        return df
    if reference is None:
        reference = pd.Timestamp(df["tx_date"].max())
    # 직전 급여일 찾기
    y, m, d = reference.year, reference.month, salary_day
    # 이번 달 급여일이 이미 지났으면 시작점 = 이번 달 급여일, 안 지났으면 = 지난 달 급여일
    candidate = pd.Timestamp(year=y, month=m, day=min(d, 28))
    if reference < candidate:
        candidate = (candidate - pd.DateOffset(months=1))
    start = candidate - pd.DateOffset(months=months - 1)
    end = candidate + pd.DateOffset(months=1) - pd.Timedelta(days=1)
    mask = (pd.to_datetime(df["tx_date"]) >= start) & (pd.to_datetime(df["tx_date"]) <= end)
    sliced = df.loc[mask].copy()
    sliced.attrs["period_start"] = start.date()
    sliced.attrs["period_end"] = end.date()
    return sliced


def load_and_prepare(
    csv_path: str | Path,
    salary_day: int,
    months: int = 1,
    mapper_name: Optional[str] = None,
) -> pd.DataFrame:
    df = load_transactions(csv_path, mapper_name=mapper_name)
    df = categorize(df)
    df = filter_by_pay_cycle(df, salary_day=salary_day, months=months)
    return df
