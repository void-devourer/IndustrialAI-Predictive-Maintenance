import os
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status

from app.crud import save_prediction, get_all_predictions
from app.database import close_pool
from app.logger import logger
from app.models import create_tables
from app.schemas import MachineInput, PredictionResponse
from app.predictor import get_thresholds, predict_machine
from app.rag import retrieve_knowledge
from app.llm import generate_maintenance_explanation


API_KEY = os.getenv("API_KEY", "").strip()
RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "30"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))

_rate_limit_buckets: dict[str, deque[float]] = defaultdict(deque)
_rate_limit_lock = threading.Lock()


def verify_api_key(x_api_key: str | None = Header(default=None)):
    if not API_KEY:
        return
    if not x_api_key or not secrets.compare_digest(x_api_key, API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )


def check_rate_limit(request: Request):
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS

    with _rate_limit_lock:
        bucket = _rate_limit_buckets[client_ip]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= RATE_LIMIT_REQUESTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again later.",
            )
        bucket.append(now)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not API_KEY:
        logger.warning("API_KEY is not set; endpoints are running without authentication")
    create_tables()
    yield
    close_pool()


app = FastAPI(title="Industrial AI Monitoring Platform", lifespan=lifespan)


@app.get("/")
def home():
    return {
        "message": "Industrial AI Monitoring Platform Running"
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/config", dependencies=[Depends(verify_api_key)])
def config():
    return {"thresholds": get_thresholds()}


@app.post(
    "/predict",
    response_model=PredictionResponse,
    dependencies=[Depends(verify_api_key), Depends(check_rate_limit)],
)
def predict(data: MachineInput):
    # 1. Run machine-learning prediction
    result = predict_machine(data)
    physics = result["physics_features"]

    # 2. Build a query from the prediction and machine conditions
    query = (
        f"{result['prediction']} "
        f"{result['risk_level']} "
        f"torque "
        f"rotational speed "
        f"tool wear "
        f"temperature"
    )

    # 3. Retrieve relevant maintenance knowledge
    try:
        knowledge = retrieve_knowledge(query)
    except Exception:
        logger.exception("Knowledge retrieval failed")
        knowledge = []

    # 4. Generate AI explanation using retrieved knowledge
    try:
        ai_explanation = generate_maintenance_explanation(
            prediction=result["prediction"],
            probability=result["failure_probability"],
            risk_level=result["risk_level"],
            machine_data={
                "air_temp": data.air_temp,
                "process_temp": data.process_temp,
                "rotational_speed": data.rotational_speed,
                "torque": data.torque,
                "tool_wear": data.tool_wear,
                "machine_type": data.machine_type,
            },
            retrieved_knowledge=knowledge,
        )
    except Exception:
        logger.exception("AI explanation generation failed")
        ai_explanation = (
            "AI explanation is temporarily unavailable. "
            "The machine prediction and risk assessment are still valid."
        )

    # 5. Add AI explanation to the response
    result["ai_explanation"] = ai_explanation

    # 6. Save prediction to PostgreSQL
    try:
        save_prediction(
            result=result,
            data=data,
            physics=physics
        )
    except Exception:
        logger.exception("Failed to save prediction")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist prediction",
        )

    # 7. Return complete result
    return result


@app.get(
    "/history",
    dependencies=[Depends(verify_api_key), Depends(check_rate_limit)],
)
def history(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    return get_all_predictions(limit=limit, offset=offset)
