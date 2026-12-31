# Industrial AI Predictive Maintenance System

An end-to-end predictive maintenance platform that combines **machine learning, physics-based feature engineering, SHAP explainability, hybrid RAG (`pgvector` + full-text search), and generative AI** to predict industrial machine failure risk and provide contextual maintenance recommendations.

The system exposes a hardened **FastAPI backend**, stores prediction history and maintenance knowledge in **PostgreSQL (`pgvector` / Supabase)**, and provides an interactive **Streamlit dashboard** deployed on **Render**.

---

## 🚀 Live Demo

- **Streamlit Dashboard:** https://industrialai-dashboard.onrender.com
- **FastAPI Backend:** https://industrialai-predictive-maintenance.onrender.com
- **API Documentation:** https://industrialai-predictive-maintenance.onrender.com/docs

---

## 🏗️ Pipeline Overview

```text
Machine Operating Data (Validated by Pydantic Bounds)
        │
        ▼
Physics-Based Feature Engineering (power, temp_difference, wear_progression)
        │
        ▼
ML Model (SHA-256 verified) + SHAP TreeExplainer
        │
        ├── Prediction, Failure Probability & Risk Level
        └── Top 3 SHAP Feature Contributions
                │
                ▼
Dynamic Hybrid RAG (pgvector cosine + PostgreSQL FTS via RRF)
                │
                ▼
Gemini AI Explanation (delimited prompt, graceful fallback)
                │
                ▼
PostgreSQL (Pooled Connections) & Streamlit Dashboard
```

---

## ✨ Key Features

- **Physics-Informed ML Prediction:** Computes mechanical power, temperature difference, and tool-wear progression from raw sensor inputs (`air_temp`, `process_temp`, `rotational_speed`, `torque`, `tool_wear`, `machine_type`).
- **SHAP Explainability:** Lazily initializes `shap.TreeExplainer` to return the top 3 contributing features (`top_risk_factors`) alongside each prediction.
- **Hybrid RAG with Automatic Fallback:** Combines `pgvector` cosine similarity (`gemini-embedding-001`, 768 dims) and PostgreSQL `tsvector` full-text search using Reciprocal Rank Fusion (RRF). Queries are built dynamically from the top SHAP risk factors and triggered engineering recommendations. Falls back cleanly to FTS → keyword search if `pgvector` or embeddings are unavailable.
- **Contextual Gemini Explanations:** Uses structured `<machine_data>` and `<maintenance_knowledge>` delimiters to reduce prompt-injection risk and degrades gracefully if the LLM API is unavailable.
- **Security & Reliability:**
  - Optional `X-API-Key` authentication verified with `secrets.compare_digest` (fails closed when `ENV=production` and `API_KEY` is missing).
  - Per-IP sliding-window rate limiting with periodic stale-bucket pruning.
  - Optional `MODEL_SHA256` integrity check before loading `models/artifacts.pkl`.
  - Bounded Pydantic validation rejecting `NaN`, `inf`, and out-of-range readings.
  - Thread-safe `psycopg2` connection pool (`ThreadedConnectionPool`) and paginated `/history` queries.
  - Non-root Docker image (`appuser`), internal-only Postgres networking, and `pg_isready` Compose healthcheck.
- **Interactive Streamlit Dashboard:** Fetches learned thresholds dynamically from `GET /config`, displays SHAP attributions and AI explanations, and supports filtering, analytics charts, and CSV export.

---

## 🔌 API Endpoints

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | No | Basic service status message |
| `GET` | `/health` | No | Lightweight health check |
| `GET` | `/config` | `X-API-Key` | Returns learned model physics thresholds |
| `POST` | `/predict` | `X-API-Key` + Rate Limit | Runs ML prediction, SHAP, hybrid RAG, Gemini explanation, and saves to DB |
| `GET` | `/history?limit=50&offset=0` | `X-API-Key` + Rate Limit | Returns paginated prediction history (`limit` capped at 200) |

### Example `POST /predict` Request

```json
{
  "air_temp": 300,
  "process_temp": 310,
  "rotational_speed": 1500,
  "torque": 40,
  "tool_wear": 100,
  "machine_type": "M"
}
```

Include `-H "X-API-Key: <your-api-key>"` when `API_KEY` is configured.

---

## 🔐 Environment Variables

Create a local `.env` file (never commit `.env` to Git):

```env
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your_password
POSTGRES_DB=predictive_maintenance
DATABASE_URL=postgresql://postgres:your_password@localhost:5432/predictive_maintenance
GEMINI_API_KEY=your_gemini_api_key
API_KEY=your_shared_api_key
MODEL_SHA256=0EB4CFFE12F1ECA089BAD0BD64679DE14818175A98F14752874F85D63DE08FB1
ENV=development
API_URL=http://localhost:8000
```

- Set **`ENV=production`** on your Render FastAPI service to enforce fail-closed authentication.
- Set the **exact same `API_KEY`** on both the FastAPI and Streamlit services.
- Python runtime is pinned to `3.12.10` via [`.python-version`](.python-version) to match the Docker image and prebuilt wheels for `scikit-learn==1.8.0`, `pydantic==2.11.3`, and `shap==0.47.2`.

---

## 🐳 Local Setup with Docker Compose (Recommended)

```powershell
docker compose up --build -d
docker compose exec api python ingest_knowledge.py
```

- **FastAPI Docs:** http://localhost:8000/docs
- **Health Check:** http://localhost:8000/health
- **Streamlit Dashboard:** http://localhost:8501

To backfill AI explanations for older prediction rows missing them:

```powershell
docker compose exec api python backfill_explanations.py
```

---

## 💻 Local Setup without Docker

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Start backend
uvicorn app.main:app --reload

# In a second terminal, ingest knowledge & start dashboard
python ingest_knowledge.py
streamlit run streamlit/app.py
```

---

## ✅ Testing & CI

Run the verification suite locally:

```powershell
python -m unittest discover -s tests -v
```

GitHub Actions (`.github/workflows/ci.yml`) automatically runs the test suite and Python syntax checks on every push and pull request to `main`.

---

## 📁 Project Structure

```text
predictive-maintenance-project/
├── .github/workflows/ci.yml   # Automated CI checks
├── .python-version            # Pins Python 3.12.10 for Render
├── app/
│   ├── main.py                # FastAPI routes, auth, rate limit, SHAP-driven RAG
│   ├── crud.py                # Pooled DB writes & paginated history queries
│   ├── database.py            # ThreadedConnectionPool context manager
│   ├── llm.py                 # Singleton Gemini client & delimited prompt
│   ├── logger.py              # Structured logging
│   ├── models.py              # Schema setup (predictions, tsvector, pgvector)
│   ├── physics.py             # Physics-derived feature engineering
│   ├── predictor.py           # SHA-256 verified model load & SHAP TreeExplainer
│   ├── rag.py                 # Hybrid RAG (pgvector + FTS + RRF)
│   └── schemas.py             # Bounded Pydantic input/output models
├── knowledge/
│   └── maintenance_guide.md   # Maintenance reference guide ingested into RAG
├── models/                    # Trained model artifact
├── streamlit/app.py           # Dashboard wired to /config, SHAP & history
├── tests/test_core.py         # Core verification tests
├── backfill_explanations.py   # Utility to backfill missing AI explanations
├── ingest_knowledge.py        # Idempotent chunking & embedding ingestion script
├── Dockerfile                 # Non-root Python 3.12 runtime image
├── docker-compose.yml         # pgvector/pgvector:pg16 + healthcheck + API + UI
└── requirements.txt           # Pinned dependencies (scikit-learn==1.8.0)
```
