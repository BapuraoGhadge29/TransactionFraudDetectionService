# Transaction Fraud Detection & Anomaly Explanation Service

A runnable Agentic AI application for detecting suspicious financial transactions and generating investigation summaries.

## Architecture

- **REST API:** FastAPI routes for detection and explanation.
- **Coordinator Agent:** Rule-based router that forwards requests to the appropriate agent.
- **Finder Agent:** LangGraph-compatible agent workflow backed by SQLite account/history queries and a Markdown RAG knowledge base.
- **Explanatory Agent:** Generates concise investigation summaries through an MCP tool.
- **MCP Server:** Exposes `explain_rule` through `/mcp/tools` and `/mcp/tools/explain_rule`.
- **Guardrails:** Removes sensitive account details before MCP context/output generation.
- **Observability:** Structured traces and LangSmith/LangChain environment configuration.

## Detection Rules

- `RULE_HIGH_VALUE`: amount above 10,000
- `RULE_LARGE_CASH_DEPOSIT`: cash deposit above 5,000
- `RULE_LARGE_CASH_WITHDRAWAL`: cash withdrawal above 5,000
- `RULE_MULTIPLE_BELOW_THRESHOLD`: at least 3 values from 800 to 999
- `RULE_SUDDEN_INCREASE`: amount above 3x historical average
- `RULE_UNUSUAL_FREQUENCY`: more than 5 transactions in the recent one-hour window

## Setup

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs`.

Transaction IDs are positive integers generated automatically by SQLite for every detected transaction. Use the returned ID when requesting an explanation.

## Example

```powershell
$detection = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/transaction/fraud -ContentType 'application/json' -Body '{"acc_no":"1001","amount":12000,"type":"debit","remarks":"large transfer"}'
$explanationBody = @{ transaction_id = $detection.transaction_id } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/transaction/fraud/explain -ContentType 'application/json' -Body $explanationBody
```

The explanation request body contains only `transaction_id`; transaction facts and recorded rule evidence are loaded from the database.

## Tests

```powershell
pytest -q
```

## Docker

```powershell
docker build -t transaction-fraud-service .
docker run --rm -p 8000:8000 transaction-fraud-service
```

For Azure DevOps deployment, import `azure-pipelines.yml` and create an Azure Container Registry service connection named `$(dockerRegistryServiceConnection)`. Override the pipeline variables `dockerRegistryServiceConnection`, `imageRepository`, `highValueThreshold`, and `cashThreshold` as needed. Set `LANGSMITH_API_KEY` to enable remote LangSmith tracing.

## MCP Client and Server

The MCP server is implemented in `app/mcp_server.py` and exposes:

- `GET /mcp/tools`
- `POST /mcp/tools/explain_rule`

The MCP client is implemented in `app/mcp_client.py`. By default, it calls the local `MCPTool` instance for tests and in-process execution. To use the MCP server over HTTP, set:

```powershell
$env:MCP_BASE_URL = "http://127.0.0.1:8000"
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## LangGraph Supervisor

`app/agents.py` implements the application workflow with a LangGraph `StateGraph`:

- `supervisor` chooses the next agent from the requested route.
- `transaction` runs fraud detection and account/history analysis.
- `document` generates the guarded explanatory summary.
- `finish` prepares the API response and returns control through `END`.

Detection routes to `transaction`, while explanation routes to `document`. The supervisor and agent nodes loop back to the supervisor until the request is complete.
