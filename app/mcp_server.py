from fastapi import APIRouter
from pydantic import BaseModel

from app.guardrails import validate_outbound_payload

router = APIRouter(prefix="/mcp", tags=["MCP"])

EXPLANATIONS = {
    "RULE_HIGH_VALUE": "The amount exceeds the institution's high-value threshold and may indicate unauthorized account use or a rapid movement of funds.",
    "RULE_LARGE_CASH_DEPOSIT": "A cash deposit above the configured threshold requires source-of-funds verification and is a common structuring indicator.",
    "RULE_LARGE_CASH_WITHDRAWAL": "A large cash withdrawal may indicate account takeover or an attempt to quickly remove funds.",
    "RULE_MULTIPLE_BELOW_THRESHOLD": "Repeated transactions just below monitoring thresholds may indicate structuring to evade reporting requirements.",
    "RULE_SUDDEN_INCREASE": "The amount is materially above the customer's historical spending pattern and warrants validation of the payee and device.",
    "RULE_UNUSUAL_FREQUENCY": "The transaction frequency is much higher than normal account activity and may indicate automated or unauthorized behavior.",
}


class MCPExplainRequest(BaseModel):
    rule_id: str
    rule_name: str | None = None
    institution_context: str | None = None


class MCPTool:
    def explain_rule(self, payload: dict) -> str:
        safe = validate_outbound_payload(payload)
        return EXPLANATIONS.get(safe.get("rule_id", ""), "No detailed explanation is available for this rule.")


mcp_tool = MCPTool()


@router.get("/tools", include_in_schema=False)
def list_tools():
    return {
        "tools": [{
            "name": "explain_rule",
            "description": "Retrieve a detailed fraud explanation for a rule id.",
            "input_schema": {"rule_id": "string", "rule_name": "string", "institution_context": "string"},
        }]
    }


@router.post("/tools/explain_rule", include_in_schema=False)
def explain_rule(request: MCPExplainRequest):
    return {"rule_id": request.rule_id, "explanation": mcp_tool.explain_rule(request.model_dump())}
