from pydantic import BaseModel, Field
from typing import Literal


class MachineInput(BaseModel):
    air_temp: float = Field(..., ge=250.0, le=350.0, allow_inf_nan=False)
    process_temp: float = Field(..., ge=250.0, le=400.0, allow_inf_nan=False)
    rotational_speed: float = Field(..., ge=0.0, le=10000.0, allow_inf_nan=False)
    torque: float = Field(..., ge=0.0, le=500.0, allow_inf_nan=False)
    tool_wear: float = Field(..., ge=0.0, le=1000.0, allow_inf_nan=False)
    machine_type: Literal["L", "M", "H"]


class PhysicsFeatures(BaseModel):
    power: float
    temp_difference: float
    wear_progression: float


class FeatureContribution(BaseModel):
    feature: str
    shap_value: float
    impact: Literal["increases_risk", "decreases_risk"]


class PredictionResponse(BaseModel):
    prediction: str
    failure_probability: float
    risk_level: str
    recommended_actions: list[str]
    physics_features: PhysicsFeatures
    top_risk_factors: list[FeatureContribution] = []
    request_id: str
    timestamp: str
    ai_explanation: str = ""
