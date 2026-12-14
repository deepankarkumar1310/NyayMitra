"""Build (or rebuild) the search index from backend/knowledge/*.md.

The server builds the index on its own on the first question, so this is
optional - use it to build ahead of time or after editing knowledge files.

Usage (from the backend folder):
    python -m app.ingest
"""

from . import config
from .rag import build_index


def main() -> None:
    if not any(config.KNOWLEDGE_DIR.glob("*.md")):
        raise SystemExit(f"No knowledge files found in {config.KNOWLEDGE_DIR}")
    index = build_index(force=True)
    docs = {c["doc"] for c in index["chunks"]}
    print(f"Indexed {len(index['chunks'])} chunks from {len(docs)} files with {index['model']}")


if __name__ == "__main__":
    main()
