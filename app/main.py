from fastapi import FastAPI, HTTPException
from fastapi.openapi.docs import get_swagger_ui_html

from app.agents import CoordinatorAgent, SuspiciousTransactionExplanatoryAgent, SuspiciousTransactionFinder
from app.database import get_transaction, save_fraud_analysis, seed_db
from app.mcp_client import MCPClient
from app.mcp_server import mcp_tool, router as mcp_router
from app.models import ExplanationRequest, ExplanationResponse, FraudResponse, TransactionRequest
from app.observability import langsmith_status, trace_span

app = FastAPI(
    title="Transaction Fraud Detection & Anomaly Explanation Service",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
)
app.include_router(mcp_router)

seed_db()
finder = SuspiciousTransactionFinder()
explanatory = SuspiciousTransactionExplanatoryAgent(MCPClient(local_tool=mcp_tool))
coordinator = CoordinatorAgent(finder, explanatory)


@app.get("/", include_in_schema=False)
def root():
    return get_swagger_ui_html(
        openapi_url="/openapi.json",
        title="Transaction Fraud Detection & Anomaly Explanation Service",
    )


@app.get("/health")
def health():
    return {"status": "healthy", "database": "ready", "langsmith": langsmith_status()}


@app.post("/transaction/fraud", response_model=FraudResponse)
def detect_fraud(transaction: TransactionRequest):
    with trace_span(
        "coordinator.detect",
        amount=transaction.amount,
        transaction_type=transaction.type,
    ):
        try:
            return coordinator.route("/transaction/fraud", transaction.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))


@app.post("/transaction/fraud/explain", response_model=ExplanationResponse)
def explain_fraud(request: ExplanationRequest):
    with trace_span("coordinator.explain", transaction_id=request.transaction_id):
        stored_transaction = get_transaction(request.transaction_id)
        if stored_transaction is None:
            raise HTTPException(
                status_code=404,
                detail="Transaction not found.",
            )
        fraud_analysis = stored_transaction["fraud_analysis"]
        rule_ids = fraud_analysis.get("violated_rule_ids", [])
        if not rule_ids:
            result = finder.find(
                stored_transaction,
                exclude_transaction_id=request.transaction_id,
            )
            rule_ids = result["violated_rule_ids"]
            if not rule_ids:
                raise HTTPException(
                    status_code=409,
                    detail="No fraud rules were triggered for this transaction.",
                )
            fraud_analysis = {
                "violated_rule_ids": rule_ids,
                "rule_evidence": result["rule_evidence"],
            }
            save_fraud_analysis(request.transaction_id, fraud_analysis)
        violated_rules = finder.rag.retrieve(rule_ids)
        rule_evidence = fraud_analysis.get("rule_evidence", {})
        for rule in violated_rules:
            rule["evidence"] = rule_evidence.get(rule["rule_id"], {})
        payload = {
            "transaction_id": stored_transaction["transaction_id"],
            "amount": stored_transaction["amount"],
            "type": stored_transaction["type"],
            "date": stored_transaction["date"],
            "violated_rules": violated_rules,
        }
        return coordinator.route("/transaction/fraud/explain", payload)
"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"