import hashlib
import os
import threading
import uuid
import joblib
import numpy as np
from pathlib import Path
from datetime import datetime, UTC

from app.physics import calculate_physics_features
from app.logger import logger

BASE_DIR = Path(__file__).resolve().parent.parent
ARTIFACTS_PATH = BASE_DIR / "models" / "artifacts.pkl"

FEATURE_NAMES = [
    "machine_type",
    "air_temp",
    "process_temp",
    "rotational_speed",
    "torque",
    "tool_wear",
    "power",
    "temp_difference",
    "wear_progression",
]


def _verify_artifact_integrity(path: Path) -> None:
    expected_sha256 = os.getenv("MODEL_SHA256", "").strip().lower()
    if not expected_sha256:
        logger.warning(
            "MODEL_SHA256 is not set; skipping integrity verification for %s",
            path.name,
        )
        return

    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            hasher.update(chunk)

    actual_sha256 = hasher.hexdigest()
    if actual_sha256 != expected_sha256:
        raise RuntimeError(
            f"Model artifact integrity check failed for {path.name}"
        )


_verify_artifact_integrity(ARTIFACTS_PATH)
artifacts = joblib.load(ARTIFACTS_PATH)

model = artifacts["model"]
thresholds = artifacts["thresholds"]

_explainer = None
_explainer_init_attempted = False
_explainer_lock = threading.Lock()


def _get_shap_explainer():
    global _explainer, _explainer_init_attempted
    if _explainer_init_attempted:
        return _explainer

    with _explainer_lock:
        if _explainer_init_attempted:
            return _explainer
        _explainer_init_attempted = True
        try:
            import shap

            # Support both bare estimators and sklearn Pipelines
            estimator = model
            if hasattr(model, "steps"):
                estimator = model.steps[-1][1]
            _explainer = shap.TreeExplainer(estimator)
            logger.info("SHAP TreeExplainer initialized for %s", type(estimator).__name__)
        except Exception as exc:
            logger.warning("SHAP explainability unavailable: %s", exc)
            _explainer = None
    return _explainer


def _compute_top_risk_factors(features: list[list[float]], top_k: int = 3) -> list[dict]:
    explainer = _get_shap_explainer()
    if explainer is None:
        return []

    try:
        arr = np.array(features, dtype=float)
        if hasattr(model, "steps") and len(model.steps) > 1:
            arr = model[:-1].transform(arr)

        shap_values = explainer.shap_values(arr)

        # Handle binary classifier output formats across SHAP versions
        if isinstance(shap_values, list):
            values = np.array(shap_values[1])[0]
        else:
            sv = np.array(shap_values)
            if sv.ndim == 3:
                values = sv[0, :, 1]
            elif sv.ndim == 2:
                values = sv[0]
            else:
                return []

        ranked = sorted(
            zip(FEATURE_NAMES, values),
            key=lambda item: abs(float(item[1])),
            reverse=True,
        )[:top_k]

        return [
            {
                "feature": name,
                "shap_value": round(float(val), 4),
                "impact": "increases_risk" if float(val) >= 0 else "decreases_risk",
            }
            for name, val in ranked
        ]
    except Exception as exc:
        logger.warning("Failed to compute SHAP values: %s", exc)
        return []


def get_thresholds() -> dict:
    return {k: float(v) for k, v in thresholds.items()}


def predict_machine(data):
    physics = calculate_physics_features(
        data.air_temp,
        data.process_temp,
        data.rotational_speed,
        data.torque,
        data.tool_wear
    )

    type_map = {
        "L": 0,
        "M": 1,
        "H": 2
    }

    features = [[
        type_map[data.machine_type],
        data.air_temp,
        data.process_temp,
        data.rotational_speed,
        data.torque,
        data.tool_wear,
        physics["power"],
        physics["temp_difference"],
        physics["wear_progression"]
    ]]

    prediction = model.predict(features)[0]
    probability = float(model.predict_proba(features)[0][1] * 100)
    top_risk_factors = _compute_top_risk_factors(features)

    # ---------------------------
    # Risk Level
    # ---------------------------
    if probability < 20:
        risk = "LOW"
    elif probability < 50:
        risk = "MODERATE"
    elif probability < 80:
        risk = "HIGH"
    else:
        risk = "CRITICAL"

    # ---------------------------
    # Engineering Recommendations
    # ---------------------------
    recommendations = []

    if physics["power"] > thresholds["power"]:
        recommendations.append(
            "Reduce rotational speed or torque to lower power output."
        )

    if physics["temp_difference"] < thresholds["temp_difference"]:
        recommendations.append(
            "Inspect the cooling system. Heat dissipation appears insufficient."
        )

    if physics["wear_progression"] > thresholds["wear_progression"]:
        recommendations.append(
            "Replace or inspect the cutting tool due to excessive wear."
        )

    if len(recommendations) == 0:
        recommendations.append(
            "Machine is operating within normal operating conditions."
        )

    request_id = str(uuid.uuid4())
    timestamp = datetime.now(UTC).isoformat()

    logger.info(
        "RequestID=%s | MachineType=%s | Prediction=%s | Probability=%.2f%% | Risk=%s",
        request_id,
        data.machine_type,
        "FAILURE" if prediction else "HEALTHY",
        probability,
        risk,
    )

    return {
        "prediction": "FAILURE" if prediction else "HEALTHY",
        "failure_probability": round(probability, 2),
        "risk_level": risk,
        "recommended_actions": recommendations,
        "physics_features": physics,
        "top_risk_factors": top_risk_factors,
        "request_id": request_id,
        "timestamp": timestamp
    }
