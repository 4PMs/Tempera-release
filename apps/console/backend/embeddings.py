"""Meaning-based retrieval for the agent knowledge, off until it is configured.

Two ways to get vectors, the first preferred because nothing leaves the machine:

* local: ``TEMPERA_EMBEDDING_DIR`` names a folder holding an ONNX multilingual-e5 model (``model*.onnx``) and its ``tokenizer.json``
  (``python scripts/fetch_embedding_model.py <dir>`` puts them there);
* remote: ``TEMPERA_EMBEDDING_URL`` and ``TEMPERA_EMBEDDING_MODEL`` name an OpenAI-compatible ``/embeddings`` endpoint, so what the agent learned
  about a customer's target is sent to that service. ``TEMPERA_EMBEDDING_KEY`` is sent as a bearer token when present.

A failed call is never an error for the caller: retrieval falls back to the words a question shares with a chunk.
"""
from __future__ import annotations

import array
import math
import os
from pathlib import Path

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


class LocalEmbedder:
    """multilingual-e5 on this machine. The model expects a role on every text, so a question and a chunk are told apart."""

    def __init__(self, directory: str | Path):
        import numpy as np
        import onnxruntime
        from tokenizers import Tokenizer

        folder = Path(directory)
        models = sorted(folder.glob("model*.onnx"))
        if not models or not (folder / "tokenizer.json").is_file():
            raise FileNotFoundError(f"no model*.onnx and tokenizer.json in {folder}")
        self._np = np
        self._session = onnxruntime.InferenceSession(str(models[0]), providers=["CPUExecutionProvider"])
        self._inputs = {i.name for i in self._session.get_inputs()}
        self._tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self._tokenizer.enable_truncation(max_length=512)
        self._tokenizer.enable_padding()
        self.model = f"local:{models[0].stem}"
        self.min_similarity = 0.80  # e5 scores everything between about 0.7 and 0.9: unrelated text stays under 0.8, a related one reaches it

    def _run(self, texts: list[str]) -> list[list[float]]:
        np = self._np
        encoded = self._tokenizer.encode_batch(texts)
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = self._session.run(None, feed)[0]
        pooled = (hidden * mask[..., None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        return (pooled / np.linalg.norm(pooled, axis=1, keepdims=True)).tolist()

    def embed(self, texts: list[str], role: str = "passage") -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), 16):
            out.extend(self._run([f"{role}: {text[:TEXT_LIMIT]}" for text in texts[start:start + 16]]))
        return out


class Embedder:
    def __init__(self, url: str, model: str, key: str | None = None, client: httpx.Client | None = None, timeout: float = 15.0):
        self.url = url.rstrip("/")
        self.min_similarity = 0.3
        self.model = model
        self._key = key
        self._client = client or httpx.Client(timeout=timeout)

    @classmethod
    def from_env(cls) -> "Embedder | LocalEmbedder | None":
        directory = os.environ.get("TEMPERA_EMBEDDING_DIR", "").strip()
        if directory:
            try:
                return LocalEmbedder(directory)
            except Exception:
                return None
        url, model = os.environ.get("TEMPERA_EMBEDDING_URL", "").strip(), os.environ.get("TEMPERA_EMBEDDING_MODEL", "").strip()
        return cls(url, model, os.environ.get("TEMPERA_EMBEDDING_KEY") or None) if url and model else None

    def embed(self, texts: list[str], role: str = "passage") -> list[list[float]]:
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
