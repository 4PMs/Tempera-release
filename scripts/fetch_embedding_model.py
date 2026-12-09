"""Download the local embedding model (multilingual-e5-small, quantised ONNX, about 135 MB) into a folder.

    python scripts/fetch_embedding_model.py ./models/e5
    TEMPERA_EMBEDDING_DIR=./models/e5 <start the console>
"""
import sys
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/intfloat/multilingual-e5-small/resolve/main/onnx/"
FILES = {"model_qint8_avx512_vnni.onnx": "model_qint8.onnx", "tokenizer.json": "tokenizer.json"}

if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "models/e5")
    target.mkdir(parents=True, exist_ok=True)
    for remote, local in FILES.items():
        print(f"{remote} -> {target / local}")
        urllib.request.urlretrieve(BASE + remote, target / local)
