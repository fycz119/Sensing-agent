"""Embedding providers.

- "openai": remote OpenAI-compatible embeddings API (production recommendation).
- "local": deterministic feature-hashing embedder. A real, reproducible vector
  representation (hashed unigrams+bigrams, L2-normalized) used when no API key
  is configured. Weaker than neural embeddings; every stored embedding records
  its provider so results are never misrepresented.
"""
from __future__ import annotations

import hashlib
import math
import re

from ..config import get_settings

_TOKEN_RE = re.compile(r"[a-z0-9+#.\-]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def hashing_embed(text: str, dim: int = 256) -> list[float]:
    tokens = tokenize(text)
    grams = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
    vec = [0.0] * dim
    for gram in grams:
        h = int.from_bytes(hashlib.blake2b(gram.encode(), digest_size=8).digest(), "big")
        idx = h % dim
        sign = 1.0 if (h >> 63) & 1 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    # pgvector returns numpy arrays on Postgres; coerce to plain Python floats
    # so truth-value checks never hit "ambiguous array" ValueError AND results
    # stay JSON-serializable (numpy float32 leaking into JSON columns raises).
    a = [float(x) for x in a] if a is not None else []
    b = [float(x) for x in b] if b is not None else []
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class EmbeddingService:
    def __init__(self):
        settings = get_settings()
        self.provider_name = settings.embedding_provider
        self.model = settings.embedding_model if self.provider_name == "openai" else "feature-hashing-v1"
        self.dim = settings.embedding_dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self.provider_name == "openai" and get_settings().openai_api_key:
            from .provider import OpenAICompatibleProvider

            settings = get_settings()
            provider = OpenAICompatibleProvider(settings.openai_base_url, settings.openai_api_key, settings.openai_model)
            vectors = provider.embed(texts, self.model)
            self.dim = len(vectors[0]) if vectors else self.dim
            return vectors
        self.provider_name = "local"
        self.model = "feature-hashing-v1"
        return [hashing_embed(t, self.dim) for t in texts]

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]