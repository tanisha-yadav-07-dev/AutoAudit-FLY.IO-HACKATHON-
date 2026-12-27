from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class TargetValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    url: HttpUrl = Field(description="Public HTTP(S) URL that the owner is authorized to audit")


class TargetValidationResponse(BaseModel):
    accepted: bool
    normalized_url: str
    hostname: str
    message: str
    execution_enabled: bool = False


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
