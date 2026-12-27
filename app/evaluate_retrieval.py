"""Small hand-written smoke evaluation; not a clinical accuracy benchmark."""
from app.workflow import INDEX

QUERIES = [
    ("intake concern onset", "DOC-01"),
    ("record context missing fields", "DOC-01"),
    ("laboratory original report", "DOC-02"),
    ("extracted field unverified", "DOC-02"),
    ("simulated human reviewer", "DOC-03"),
    ("no care decisions generated", "DOC-03"),
    ("automated tests release versions", "DOC-04"),
    ("build application software release", "DOC-04"),
    ("backup snapshots restore", "DOC-05"),
    ("database recovery infrastructure", "DOC-05"),
    ("keyboard navigation readable text", "DOC-06"),
    ("accessible interface labels", "DOC-06"),
]


def evaluate():
    correct = 0
    for query, expected in QUERIES:
        hits = INDEX.search(query, limit=1)
        actual = hits[0].document_id if hits else None
        correct += actual == expected
        print(f"{'PASS' if actual == expected else 'FAIL'} {query!r}: {actual} (expected {expected})")
    print(f"Top-1 accuracy on {len(QUERIES)} invented queries: {correct}/{len(QUERIES)}")
    return correct


if __name__ == "__main__":
    raise SystemExit(0 if evaluate() == len(QUERIES) else 1)
