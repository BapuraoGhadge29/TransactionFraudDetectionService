from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class TransactionRequest(BaseModel):
    acc_no: str = Field(min_length=1)
    amount: float = Field(gt=0)
    type: str
    remarks: Optional[str] = None
    date: Optional[datetime] = None


class ViolatedRule(BaseModel):
    rule_id: str
    name: str
    explanation: str


class ExplanationRequest(BaseModel):
    transaction_id: int = Field(gt=0)


class FraudResponse(BaseModel):
    transaction_id: int
    acc_no: str
    suspicious: bool
    violated_rules: list[ViolatedRule]


class ExplanationResponse(BaseModel):
    transaction_id: int
    amount: float
    type: str
    date: str
    summary: str
    violated_rules: list[ViolatedRule]
