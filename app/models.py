from app.database import get_connection
from app.logger import logger

EMBEDDING_DIM = 768


def create_tables():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS predictions (
                    id SERIAL PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    machine_type TEXT NOT NULL,

                    air_temp REAL,
                    process_temp REAL,
                    rotational_speed REAL,
                    torque REAL,
                    tool_wear REAL,

                    power REAL,
                    temp_difference REAL,
                    wear_progression REAL,

                    prediction TEXT,
                    probability REAL,
                    risk_level TEXT,
                    ai_explanation TEXT DEFAULT ''
                )
            """)

            cursor.execute("""
                ALTER TABLE predictions
                ADD COLUMN IF NOT EXISTS ai_explanation TEXT DEFAULT ''
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_documents (
                    id SERIAL PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL
                )
            """)

            # Full-text search column & GIN index (works on vanilla PostgreSQL)
            cursor.execute("""
                ALTER TABLE knowledge_documents
                ADD COLUMN IF NOT EXISTS tsv tsvector
                GENERATED ALWAYS AS (
                    to_tsvector('english', coalesce(title, '') || ' ' || coalesce(content, ''))
                ) STORED
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_knowledge_documents_tsv
                ON knowledge_documents USING gin(tsv)
            """)
        conn.commit()

        # Optional pgvector upgrade (does not crash if extension isn't installed)
        try:
            with conn.cursor() as cursor:
                cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
                cursor.execute(f"""
                    ALTER TABLE knowledge_documents
                    ADD COLUMN IF NOT EXISTS embedding vector({EMBEDDING_DIM})
                """)
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS idx_knowledge_documents_embedding
                    ON knowledge_documents
                    USING hnsw (embedding vector_cosine_ops)
                """)
            conn.commit()
            logger.info("pgvector extension and embedding column ready")
        except Exception as exc:
            conn.rollback()
            logger.warning(
                "pgvector not available; falling back to PostgreSQL full-text search (%s)",
                exc,
            )
