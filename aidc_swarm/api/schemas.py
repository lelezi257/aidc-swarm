from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field, SecretStr


class Publication(BaseModel):
    version: str = Field(min_length=64,max_length=64)
    revision: int = Field(ge=0)
    active: bool
    assignments: dict[str, str] = Field(default_factory=dict, max_length=64)

class ProposalReview(BaseModel):
    command: str | None = Field(default=None, max_length=8192)
    expected: str | None = Field(default=None, max_length=500)
    reason: str = Field(default="", max_length=2000)


class DecisionReason(BaseModel):
    reason: str = Field(min_length=1, max_length=2000, pattern=r"\S")


class Handoff(BaseModel):
    key: str = Field(min_length=1,max_length=150)
    text: str = Field(default="",max_length=16000)

class Input(BaseModel):
    key: str = Field(min_length=1, max_length=150)
    text: str = Field(min_length=1, max_length=16000)

class ReplyRoute(BaseModel):
    session: str = Field(min_length=1,max_length=500)
    channel_id: str = Field(min_length=1,max_length=200)
    context_token: SecretStr | None = Field(default=None,max_length=8192)

class ChannelInput(Input):
    route: ReplyRoute | None = None

class BotConfig(BaseModel):
    revision: int = Field(ge=0)
    bot_id: str = Field(min_length=1,max_length=512)
    secret: SecretStr = Field(min_length=1,max_length=8192)

class ScanCode(BaseModel):
    kind: Literal["url","encode","data_url"]
    value: str = Field(min_length=1,max_length=200000)

class LoginProgress(BaseModel):
    phase: str = Field(max_length=40)
    qr: ScanCode | None = None

class ModelCredential(BaseModel):
    api_key: SecretStr


class ModelInput(BaseModel):
    label: str = Field(min_length=1,max_length=100)
    model: str = Field(min_length=1,max_length=150)
    endpoint: str = Field(min_length=1,max_length=1000)
    api_key: SecretStr

class AlertSelector(BaseModel):
    source: str = Field(min_length=1, max_length=150)
    labels: dict[str, str] = Field(min_length=1, max_length=32)

class RuleChange(BaseModel):
    revision: str = Field(min_length=64, max_length=64)
    rule: AlertSelector | None
    revert: bool = False

class DispatchChange(BaseModel):
    revision: int = Field(ge=0)
    paused: bool
    active_limit: int = Field(ge=0, le=2147483647)

class Observation(BaseModel):
    deadline: int
    condition: str = Field(min_length=1,max_length=1000)

class Document(BaseModel):
    kind: str
    name: str
    summary: str = Field(min_length=1,max_length=500)
    source: str = Field(min_length=1,max_length=1000)
    body: str = Field(min_length=1,max_length=64000)

class WorkerRole(BaseModel):
    revision: int = Field(ge=0)
    name: str = Field(min_length=1,max_length=80)
    specialty: str = Field(min_length=1,max_length=1000)

class Employee(BaseModel):
    experience: list[str] = Field(default_factory=list,max_length=100)
    model_profile: int | None = None
    name: str = Field(min_length=1, max_length=80)
    specialty: str = Field(min_length=1, max_length=1000)
