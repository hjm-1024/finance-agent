"""Ollama 클라이언트 래퍼. 로컬 추론만 수행 — 외부 네트워크 호출 없음."""
from __future__ import annotations

import os
from typing import Any, Optional

import ollama

DEFAULT_MODEL = os.environ.get("FINANCE_AGENT_MODEL", "qwen3:14b-q4_K_M")
FALLBACK_MODEL = os.environ.get("FINANCE_AGENT_FALLBACK", "qwen3:14b-q4_K_M")
EMBED_MODEL = os.environ.get("FINANCE_AGENT_EMBED", "bge-m3")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")


_client: Optional[ollama.Client] = None


def client() -> ollama.Client:
    global _client
    if _client is None:
        _client = ollama.Client(host=OLLAMA_HOST)
    return _client


def chat(
    messages: list[dict],
    *,
    model: str = DEFAULT_MODEL,
    tools: Optional[list[dict]] = None,
    temperature: float = 0.2,
    options: Optional[dict] = None,
) -> dict:
    """동기 chat. tools 가 주어지면 함수 호출 가능.

    반환: ollama 응답 dict (`message`, `done`, ...)
    """
    opts = {"temperature": temperature}
    if options:
        opts.update(options)
    kwargs: dict[str, Any] = {"model": model, "messages": messages, "options": opts}
    if tools:
        kwargs["tools"] = tools
    return client().chat(**kwargs)


def embed(texts: list[str], model: str = EMBED_MODEL) -> list[list[float]]:
    """문장 임베딩. ollama embed API."""
    if not texts:
        return []
    out: list[list[float]] = []
    for t in texts:
        resp = client().embeddings(model=model, prompt=t)
        out.append(resp["embedding"])
    return out


def _has_model(installed: list[str], wanted: str) -> bool:
    """`qwen3:32b-q4_K_M` vs `qwen3:32b-q4_K_M` 또는 `bge-m3` vs `bge-m3:latest` 매칭."""
    base = wanted.split(":")[0]
    return any(n == wanted or n.split(":")[0] == base for n in installed)


def health_check() -> dict:
    """Ollama 서버·모델 상태 확인."""
    try:
        models = client().list()
        names = []
        for m in models.get("models", []) if isinstance(models, dict) else models.models:
            if isinstance(m, dict):
                names.append(m.get("model") or m.get("name"))
            else:
                names.append(getattr(m, "model", None) or getattr(m, "name", None))
        names = [n for n in names if n]
        return {
            "ok": True,
            "host": OLLAMA_HOST,
            "models_installed": names,
            "main_model_ready": _has_model(names, DEFAULT_MODEL),
            "embed_model_ready": _has_model(names, EMBED_MODEL),
        }
    except Exception as e:
        return {"ok": False, "host": OLLAMA_HOST, "error": str(e)}