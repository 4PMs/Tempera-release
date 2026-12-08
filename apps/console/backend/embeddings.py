"""Meaning-based retrieval for the agent knowledge, off until it is configured.

Chunk text is sent to an OpenAI-compatible ``/embeddings`` endpoint, so what the agent learned about a customer's target leaves this machine.
That is why nothing here runs unless ``TEMPERA_EMBEDDING_URL`` and ``TEMPERA_EMBEDDING_MODEL`` are set; ``TEMPERA_EMBEDDING_KEY`` is sent as a
bearer token when present. A failed call is never an error for the caller: retrieval falls back to the words a question shares with a chunk.
"""
from __future__ import annotations

import array
import math
import os

import httpx

BATCH = 64
TEXT_LIMIT = 4000


def pack(vector: list[float]) -> bytes:
    return array.array("f", vector).tobytes()


def unpack(blob: bytes) -> list[float]:
    values = array.array("f")
    values.frombytes(blob)
    return list(values)


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


class Embedder:
    def __init__(self, url: str, model: str, key: str | None = None, client: httpx.Client | None = None, timeout: float = 15.0):
        self.url = url.rstrip("/")
        self.model = model
        self._key = key
        self._client = client or httpx.Client(timeout=timeout)

    @classmethod
    def from_env(cls) -> "Embedder | None":
        url, model = os.environ.get("TEMPERA_EMBEDDING_URL", "").strip(), os.environ.get("TEMPERA_EMBEDDING_MODEL", "").strip()
        return cls(url, model, os.environ.get("TEMPERA_EMBEDDING_KEY") or None) if url and model else None

    def embed(self, texts: list[str]) -> list[list[float]]:
        """One vector per text, in order. Raises on any failure so a caller never stores a partial answer."""
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        out: list[list[float]] = []
        for start in range(0, len(texts), BATCH):
            batch = [text[:TEXT_LIMIT] or " " for text in texts[start:start + BATCH]]
            reply = self._client.post(f"{self.url}/embeddings", json={"model": self.model, "input": batch}, headers=headers)
            reply.raise_for_status()
            data = sorted(reply.json()["data"], key=lambda item: item["index"])
            if len(data) != len(batch):
                raise ValueError("embedding endpoint returned a different number of vectors")
            out.extend([float(x) for x in item["embedding"]] for item in data)
        return out
