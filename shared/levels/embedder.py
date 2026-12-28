from __future__ import annotations

from pathlib import Path

from shared.config import ROOT, get_settings

MODEL_NAME = "intfloat/multilingual-e5-small"
DIMS = 384


class Embedder:
    def __init__(self, model_path: str | None = None, batch_size: int = 32) -> None:
        path = Path(model_path or get_settings().embedding_model_path)
        self.path = path if path.is_absolute() else ROOT / path
        self.batch_size = batch_size
        self._model = None

    @property
    def model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(str(self.path), device="cpu")
        return self._model

    def _encode(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, batch_size=self.batch_size, normalize_embeddings=True,
                                 show_progress_bar=False).tolist()

    def passages(self, texts: list[str]) -> list[list[float]]:
        return self._encode([f"passage: {t}" for t in texts])

    def query(self, text: str) -> list[float]:
        return self._encode([f"query: {text}"])[0]
