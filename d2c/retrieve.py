"""Choose the few pages worth sending to the model (BM25 keyword ranking, no AI)."""
import math
import re
from collections import Counter

from .pdf import Page

# One question per kind of evidence; the best pages for each are kept.
QUESTIONS = {
    "ordering": "ordering information part number positions {part}",
    "dimensions": "dimensions table dim description mm in header body width height wall floor tail",
    "drawing": "outline drawing top view section letters dimension",
}


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def rank(question: str, pages: list[Page], k1=1.5, b=0.75) -> list[Page]:
    docs = [Counter(words(p.text)) for p in pages]
    average = sum(d.total() for d in docs) / len(docs) or 1

    def score(d: Counter) -> float:
        total = 0.0
        for w in set(words(question)):
            n = sum(w in other for other in docs)
            idf = math.log(1 + (len(docs) - n + 0.5) / (n + 0.5))
            total += idf * d[w] * (k1 + 1) / (d[w] + k1 * (1 - b + b * d.total() / average))
        return total

    order = sorted(range(len(pages)), key=lambda i: -score(docs[i]))
    return [pages[i] for i in order]


def retrieve(pages: list[Page], part: str, per_question: int = 2) -> list[Page]:
    keep = {}
    for q in QUESTIONS.values():
        for p in rank(q.format(part=part), pages)[:per_question]:
            keep[p.number] = p
    return [keep[n] for n in sorted(keep)]
