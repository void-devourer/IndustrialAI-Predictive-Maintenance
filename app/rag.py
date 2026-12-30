import os
from app.database import get_connection
from app.logger import logger

EMBEDDING_DIM = 768
EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
RRF_K = 60


def get_embedding(text: str) -> list[float] | None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        response = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=text,
            config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIM),
        )
        if response.embeddings:
            return list(response.embeddings[0].values)
    except Exception as exc:
        logger.warning("Embedding generation failed; using FTS fallback: %s", exc)
    return None


def _format_pgvector(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(v):.8f}" for v in vec) + "]"


def _hybrid_search(query: str, embedding: list[float], limit: int) -> list[dict]:
    vec_literal = _format_pgvector(embedding)
    sql = """
        WITH vector_search AS (
            SELECT
                id, title, content, source,
                1.0 / (%s + ROW_NUMBER() OVER (ORDER BY embedding <=> %s::vector)) AS vec_score
            FROM knowledge_documents
            WHERE embedding IS NOT NULL
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        ),
        text_search AS (
            SELECT
                id, title, content, source,
                1.0 / (%s + ROW_NUMBER() OVER (
                    ORDER BY ts_rank_cd(tsv, plainto_tsquery('english', %s)) DESC
                )) AS txt_score
            FROM knowledge_documents
            WHERE tsv @@ plainto_tsquery('english', %s)
            ORDER BY ts_rank_cd(tsv, plainto_tsquery('english', %s)) DESC
            LIMIT %s
        ),
        combined AS (
            SELECT
                COALESCE(v.id, t.id) AS id,
                COALESCE(v.title, t.title) AS title,
                COALESCE(v.content, t.content) AS content,
                COALESCE(v.source, t.source) AS source,
                COALESCE(v.vec_score, 0.0) + COALESCE(t.txt_score, 0.0) AS score
            FROM vector_search v
            FULL OUTER JOIN text_search t ON v.id = t.id
        )
        SELECT id, title, content, source, score
        FROM combined
        ORDER BY score DESC
        LIMIT %s
    """
    candidates = max(limit * 3, 10)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    RRF_K, vec_literal, vec_literal, candidates,
                    RRF_K, query, query, query, candidates,
                    limit,
                ),
            )
            rows = cur.fetchall()

    return [
        {
            "id": row[0],
            "title": row[1],
            "content": row[2],
            "source": row[3],
            "score": float(row[4]),
        }
        for row in rows
    ]


def _fts_search(query: str, limit: int) -> list[dict]:
    sql = """
        SELECT
            id, title, content, source,
            ts_rank_cd(tsv, plainto_tsquery('english', %s)) AS score
        FROM knowledge_documents
        WHERE tsv @@ plainto_tsquery('english', %s)
        ORDER BY score DESC
        LIMIT %s
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (query, query, limit))
            rows = cur.fetchall()

    return [
        {
            "id": row[0],
            "title": row[1],
            "content": row[2],
            "source": row[3],
            "score": float(row[4]),
        }
        for row in rows
    ]


def _keyword_fallback(query: str, limit: int) -> list[dict]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, title, content, source
                FROM knowledge_documents
                ORDER BY id DESC
            """)
            documents = cur.fetchall()

    query_words = {
        word.lower().strip(".,!?")
        for word in query.split()
        if len(word) > 3
    }

    results = []
    for doc_id, title, content, source in documents:
        text = content.lower()
        score = sum(1 for word in query_words if word in text)
        results.append({
            "id": doc_id,
            "title": title,
            "content": content,
            "source": source,
            "score": float(score),
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]


def retrieve_knowledge(query: str, limit: int = 3):
    safe_limit = max(1, min(limit, 10))

    # 1. Try Hybrid RAG (pgvector cosine similarity + PostgreSQL FTS via RRF)
    embedding = get_embedding(query)
    if embedding is not None:
        try:
            results = _hybrid_search(query, embedding, safe_limit)
            if results:
                return results
        except Exception as exc:
            logger.warning("Hybrid pgvector search failed; trying FTS: %s", exc)

    # 2. Fall back to PostgreSQL Full-Text Search
    try:
        results = _fts_search(query, safe_limit)
        if results:
            return results
    except Exception as exc:
        logger.warning("PostgreSQL FTS failed; using keyword fallback: %s", exc)

    # 3. Last-resort keyword fallback
    return _keyword_fallback(query, safe_limit)
