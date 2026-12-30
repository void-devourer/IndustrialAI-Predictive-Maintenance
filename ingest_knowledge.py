"""Ingest documents from knowledge/ into PostgreSQL knowledge_documents.

Supports .md, .txt, and (if pypdf is installed) .pdf files.
Generates embeddings when GEMINI_API_KEY and pgvector are available.
"""

from pathlib import Path

from app.database import get_connection, close_pool
from app.models import create_tables
from app.rag import _format_pgvector, get_embedding

KNOWLEDGE_DIR = Path(__file__).resolve().parent / "knowledge"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    chunks = []
    start = 0
    step = max(size - overlap, 1)
    while start < len(cleaned):
        end = start + size
        chunks.append(cleaned[start:end])
        start += step
    return chunks


def extract_text(path: Path) -> str:
    if path.stat().st_size == 0:
        print(f"Skipping {path.name} (file is empty)")
        return ""
    if path.suffix.lower() in {".md", ".txt"}:
        return path.read_text(encoding="utf-8", errors="ignore")
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        except ImportError:
            print(f"Skipping {path.name} (install pypdf to ingest PDFs)")
            return ""
        except Exception as exc:
            print(f"Skipping {path.name} (could not read PDF: {exc})")
            return ""
    return ""


def ingest():
    create_tables()
    if not KNOWLEDGE_DIR.exists():
        print(f"Directory not found: {KNOWLEDGE_DIR}")
        return

    files = sorted(
        p for p in KNOWLEDGE_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".md", ".txt", ".pdf"}
    )

    inserted = 0
    for path in files:
        text = extract_text(path)
        chunks = chunk_text(text)
        if not chunks:
            continue

        # Replace existing chunks for this source so re-runs stay idempotent
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM knowledge_documents WHERE source = %s",
                    (path.name,),
                )
            conn.commit()

        for idx, chunk in enumerate(chunks, start=1):
            title = f"{path.stem} (part {idx})"
            source = path.name
            embedding = get_embedding(chunk)

            with get_connection() as conn:
                with conn.cursor() as cur:
                    if embedding is not None:
                        try:
                            cur.execute(
                                """
                                INSERT INTO knowledge_documents (title, content, source, embedding)
                                VALUES (%s, %s, %s, %s::vector)
                                """,
                                (title, chunk, source, _format_pgvector(embedding)),
                            )
                            conn.commit()
                            inserted += 1
                            continue
                        except Exception:
                            conn.rollback()

                    cur.execute(
                        """
                        INSERT INTO knowledge_documents (title, content, source)
                        VALUES (%s, %s, %s)
                        """,
                        (title, chunk, source),
                    )
                conn.commit()
                inserted += 1

    close_pool()
    print(f"Ingested {inserted} chunks from {len(files)} file(s).")


if __name__ == "__main__":
    ingest()
