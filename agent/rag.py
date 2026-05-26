"""RAG 인덱스 — 문서(MD/PDF/DOCX/XLSX/TXT)를 청킹 → 임베딩 → Chroma 로컬 인덱스.

사용:
    python -m agent.rag --build
    from agent.rag import search; hits = search("연금저축 한도", k=4)
"""
from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path
from typing import Iterable

import chromadb

from agent.doc_loaders import SUPPORTED_EXTS, doctype_for, load_text
from agent.llm import EMBED_MODEL, embed

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = PROJECT_ROOT / "data" / "rag_docs"
CHROMA_DIR = PROJECT_ROOT / ".chroma"
COLLECTION = "finance_docs"

CHUNK_TARGET_CHARS = 600
CHUNK_OVERLAP_CHARS = 80


def _chunks(text: str, source: str) -> Iterable[dict]:
    """Markdown 헤더 단위 분할 + 상위 헤더 breadcrumb 를 본문 앞에 prefix 로 포함.

    이렇게 하면 \"2.1 개요\" 같은 짧은 절도 임베딩에 \"연금저축\" 등 상위 키워드가 들어가
    검색 품질이 개선된다.
    """
    lines = text.splitlines()
    # 현재 헤더 경로를 레벨별로 추적
    stack: dict[int, str] = {}
    sections: list[tuple[str, list[str], str]] = []  # (heading, lines, breadcrumb)
    cur_heading = "(intro)"
    cur_breadcrumb = ""
    buf: list[str] = []
    for line in lines:
        m = re.match(r"^(#{1,4})\s+(.+)$", line)
        if m:
            if buf:
                sections.append((cur_heading, buf, cur_breadcrumb))
            level = len(m.group(1))
            cur_heading = m.group(2).strip()
            # 같거나 깊은 레벨 헤더는 제거 후 현재 레벨 갱신
            for k in list(stack.keys()):
                if k >= level:
                    del stack[k]
            stack[level] = cur_heading
            cur_breadcrumb = " > ".join(stack[k] for k in sorted(stack.keys()))
            buf = []
        else:
            buf.append(line)
    if buf:
        sections.append((cur_heading, buf, cur_breadcrumb))

    chunk_idx = 0
    for heading, lines_, breadcrumb in sections:
        body = "\n".join(lines_).strip()
        if not body:
            continue
        # 윈도우 분할 — 각 청크에 breadcrumb prefix 추가
        prefix = f"[{breadcrumb}]\n" if breadcrumb else ""
        start = 0
        while start < len(body):
            end = min(len(body), start + CHUNK_TARGET_CHARS)
            piece = body[start:end].strip()
            if piece:
                text_with_ctx = prefix + piece
                yield {
                    "id": _hash_id(source, chunk_idx, heading),
                    "text": text_with_ctx,
                    "heading": heading,
                    "breadcrumb": breadcrumb,
                    "source": source,
                    "chunk_index": chunk_idx,
                }
                chunk_idx += 1
            start = end - CHUNK_OVERLAP_CHARS if end < len(body) else end


def _hash_id(source: str, idx: int, heading: str) -> str:
    return hashlib.sha1(f"{source}|{idx}|{heading}".encode("utf-8")).hexdigest()[:16]


def _generic_chunks(text: str, source: str) -> Iterable[dict]:
    """비-Markdown 문서(PDF/DOCX/XLSX/TXT)용 청커.

    LangChain `RecursiveCharacterTextSplitter` 로 문단 → 줄 → 문장 → 공백 순서로
    분할한다. 결과 형태는 `_chunks()` 와 호환 (heading/breadcrumb 는 비어둠).
    """
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_TARGET_CHARS,
        chunk_overlap=CHUNK_OVERLAP_CHARS,
        separators=["\n\n", "\n", "。", ". ", " ", ""],
        keep_separator=False,
    )
    pieces = splitter.split_text(text)
    for i, piece in enumerate(pieces):
        piece = piece.strip()
        if not piece:
            continue
        yield {
            "id": _hash_id(source, i, ""),
            "text": piece,
            "heading": "",
            "breadcrumb": "",
            "source": source,
            "chunk_index": i,
        }


def _collection():
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return client.get_or_create_collection(
        name=COLLECTION,
        metadata={"embed_model": EMBED_MODEL, "hnsw:space": "cosine"},
    )


def build_index(verbose: bool = True) -> int:
    """data/rag_docs/*.md 를 모두 청킹·임베딩·저장. 기존 인덱스는 초기화."""
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    col = client.get_or_create_collection(
        name=COLLECTION,
        metadata={"embed_model": EMBED_MODEL, "hnsw:space": "cosine"},
    )

    ids, docs, metas = [], [], []
    files = [p for p in sorted(DOCS_DIR.iterdir()) if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS]
    for path in files:
        doctype = doctype_for(path)
        text = load_text(path)
        if not text.strip():
            if verbose:
                print(f"  ! {path.name} — 텍스트 추출 실패/빈 문서")
            continue
        chunker = _chunks if doctype == "markdown" else _generic_chunks
        for ch in chunker(text, source=path.name):
            ids.append(ch["id"])
            docs.append(ch["text"])
            metas.append({
                "source": ch["source"],
                "doctype": doctype,
                "heading": ch["heading"],
                "breadcrumb": ch.get("breadcrumb", ""),
                "chunk_index": ch["chunk_index"],
            })
            if verbose:
                label = ch["heading"] or f"chunk {ch['chunk_index']}"
                print(f"  + {path.name} ({doctype}) [{label}] ({len(ch['text'])}자)")

    if not docs:
        print("[rag] 인덱싱할 문서가 없음")
        return 0

    if verbose:
        print(f"[rag] {len(docs)}개 청크 임베딩 중... (model={EMBED_MODEL})")
    embeddings = embed(docs)
    col.add(ids=ids, documents=docs, metadatas=metas, embeddings=embeddings)
    if verbose:
        print(f"[rag] 완료. 컬렉션='{COLLECTION}' 위치={CHROMA_DIR}")
    return len(docs)


def search(
    query: str,
    k: int = 4,
    source: str | None = None,
    doctype: str | None = None,
) -> list[dict]:
    """단일 검색. source/doctype 메타로 한정 가능.

    Chroma의 where 필터는 non-ASCII 값에서 동작하지 않으므로,
    한국어 파일명은 Python 후처리 필터로 처리한다.
    """
    col = _collection()
    qemb = embed([query])
    if not qemb:
        return []

    # ASCII-safe 값만 Chroma where 필터에 사용
    chroma_conds = []
    py_filters: dict[str, str] = {}

    if source:
        if source.isascii():
            chroma_conds.append({"source": source})
        else:
            py_filters["source"] = source  # Python 후처리
    if doctype:
        chroma_conds.append({"doctype": doctype})  # doctype은 항상 ASCII

    if len(chroma_conds) == 1:
        where = chroma_conds[0]
    elif len(chroma_conds) > 1:
        where = {"$and": chroma_conds}
    else:
        where = None

    # 한국어 source 후처리가 필요하면 충분히 많이 가져온다
    fetch_k = k * 20 if py_filters else k

    res = col.query(query_embeddings=qemb, n_results=fetch_k, where=where)
    hits: list[dict] = []
    if not res.get("ids") or not res["ids"][0]:
        return hits
    for i in range(len(res["ids"][0])):
        meta = res["metadatas"][0][i]
        hits.append({
            "text": res["documents"][0][i],
            "source": meta.get("source"),
            "doctype": meta.get("doctype"),
            "heading": meta.get("heading"),
            "score": float(res.get("distances", [[0]])[0][i]) if res.get("distances") else None,
        })

    if py_filters:
        hits = [h for h in hits if all(h.get(f) == v for f, v in py_filters.items())]

    return hits[:k]


def search_balanced(query: str, source_quotas: dict[str, int]) -> list[dict]:
    """문서별 할당량(source → k) 만큼 각각 검색해 합침. 동일 청크 중복 제거."""
    seen: dict[tuple[str, str], dict] = {}
    out: list[dict] = []
    for src, k in source_quotas.items():
        for h in search(query, k=k, source=src):
            key = (h["source"], h["heading"])
            if key in seen:
                continue
            seen[key] = h
            out.append(h)
    return out


def is_built() -> bool:
    if not CHROMA_DIR.exists():
        return False
    try:
        col = _collection()
        return col.count() > 0
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true", help="인덱스 (재)생성")
    parser.add_argument("--query", help="테스트 검색")
    args = parser.parse_args()
    if args.build:
        build_index()
    if args.query:
        for h in search(args.query):
            print(f"- [{h['source']} / {h['heading']}] (score={h['score']:.3f})")
            print(f"    {h['text'][:120]}...")


if __name__ == "__main__":
    main()
