"""Small transparent TF-IDF vector index for the invented checklist corpus.

No external embedding requests, patient data, or medical guideline corpus.
Vectors are sparse lexical features, not neural semantic embeddings.
"""
from collections import Counter
from dataclasses import dataclass
from math import log, sqrt
import re


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


@dataclass(frozen=True)
class Hit:
    document_id: str
    score: float


class TfidfIndex:
    def __init__(self, documents: dict[str, str]):
        if not documents:
            raise ValueError("Index needs documents.")
        self.documents = dict(documents)
        counts = [Counter(tokens(text)) for text in documents.values()]
        frequency = Counter(word for count in counts for word in count)
        self.idf = {word: log((1 + len(counts)) / (1 + df)) + 1 for word, df in frequency.items()}
        self.vectors = {key: self._vector(text) for key, text in documents.items()}

    def _vector(self, text: str) -> dict[str, float]:
        raw = {word: count * self.idf[word] for word, count in Counter(tokens(text)).items() if word in self.idf}
        norm = sqrt(sum(value * value for value in raw.values()))
        return {word: value / norm for word, value in raw.items()} if norm else {}

    def search(self, query: str, limit: int = 2) -> list[Hit]:
        if limit < 1:
            raise ValueError("limit must be positive.")
        vector = self._vector(query)
        hits = []
        for key, doc in self.vectors.items():
            score = sum(value * doc.get(word, 0.0) for word, value in vector.items())
            if score > 0:
                hits.append(Hit(key, min(score, 1.0)))
        return sorted(hits, key=lambda hit: (-hit.score, hit.document_id))[:limit]
