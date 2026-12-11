"""Embedding providers (local deterministic hash/subword & OpenAI) for pgvector search."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from docflow.core.config import Settings, get_settings

TOKEN_RE = re.compile(r"[a-z0-9]+")


class EmbeddingProviderProtocol(Protocol):
    dim: int
    name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class LocalHashEmbedder:
    """Zero-dependency 384-d semantic-subword hashing embedder for offline/demo/CI use."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim
        self.name = "local-hash-384"

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = TOKEN_RE.findall(text.lower())
        if not tokens:
            vec[0] = 1.0
            return vec

        for tok in tokens:
            # Unigram feature + character trigram subwords for morphological similarity
            features = [f"w:{tok}"]
            if len(tok) >= 4:
                features.extend(f"g:{tok[i : i + 3]}" for i in range(len(tok) - 2))
            for feat in features:
                digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
                idx = int.from_bytes(digest[:4], "big") % self.dim
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                weight = 1.5 if feat.startswith("w:") else 0.6
                vec[idx] += sign * weight

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [round(v / norm, 6) for v in vec]
        return vec

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


class OpenAIEmbedder:
    """Hosted OpenAI embedding provider (text-embedding-3-small at 384 dims)."""

    def __init__(self, settings: Settings) -> None:
        from openai import OpenAI

        self.dim = settings.embedding_dim
        self.name = settings.openai_embedding_model
        self._client = OpenAI(api_key=settings.openai_api_key, timeout=settings.llm_timeout_seconds)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        resp = self._client.embeddings.create(
            model=self.name,
            input=texts,
            dimensions=self.dim,
        )
        return [list(item.embedding) for item in resp.data]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProviderProtocol:
    """Return configured embedding provider."""
    cfg = settings or get_settings()
    if cfg.embedding_provider == "openai" and cfg.openai_api_key:
        return OpenAIEmbedder(cfg)
    return LocalHashEmbedder(dim=cfg.embedding_dim)
