"""Guideline search with BM25. For a few hundred short documents this is more predictable than embeddings."""

import json
import math
import re
from collections import Counter
from pathlib import Path

_K1, _B = 1.5, 0.75


def _words(text: str) -> list[str]:
    # A crude plural strip keeps "migrations" and "migration" together.
    return [
        w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2
    ]


class Guidelines:
    def __init__(self, file: Path):
        self._items = {item["id"]: item for item in json.loads(file.read_text())}
        self._terms = {
            key: Counter(_words(" ".join([item["title"], item["text"], *item["tags"] * 2])))
            for key, item in self._items.items()
        }
        self._average = sum(t.total() for t in self._terms.values()) / len(self._terms)

    def get(self, guideline_id: str) -> dict | None:
        return self._items.get(guideline_id)

    def search(self, query: str, limit: int) -> list[dict]:
        scores: Counter = Counter()
        for word in set(_words(query)):
            holders = [key for key, terms in self._terms.items() if word in terms]
            idf = math.log(1 + (len(self._terms) - len(holders) + 0.5) / (len(holders) + 0.5))
            for key in holders:
                count, length = self._terms[key][word], self._terms[key].total()
                scores[key] += idf * count * (_K1 + 1) / (count + _K1 * (1 - _B + _B * length / self._average))
        return [self._items[key] | {"score": round(score, 3)} for key, score in scores.most_common(limit)]
