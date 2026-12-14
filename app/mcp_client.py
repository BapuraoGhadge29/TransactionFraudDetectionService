import os
from typing import Any

import httpx

from app.guardrails import validate_outbound_payload


class MCPClient:
    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
        local_tool: Any | None = None,
    ):
        configured_url = base_url or os.getenv("MCP_BASE_URL")
        self.base_url = configured_url.rstrip("/") if configured_url else None
        self.timeout = timeout
        self.transport = transport
        self.local_tool = local_tool

    def list_tools(self) -> dict:
        if not self.base_url:
            if self.local_tool is None:
                raise RuntimeError("MCP server URL is not configured")
            return {
                "tools": [{
                    "name": "explain_rule",
                    "description": "Retrieve a detailed fraud explanation for a rule id.",
                    "input_schema": {"rule_id": "string", "rule_name": "string", "institution_context": "string"},
                }]
            }

        with httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout,
            transport=self.transport,
        ) as client:
            response = client.get("/mcp/tools")
            response.raise_for_status()
            return response.json()

    def explain_rule(self, payload: dict) -> str:
        safe = validate_outbound_payload(payload)

        if not self.base_url:
            if self.local_tool is None:
                raise RuntimeError("MCP server URL is not configured")
            return self.local_tool.explain_rule(safe)

        with httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout,
            transport=self.transport,
        ) as client:
            response = client.post("/mcp/tools/explain_rule", json=safe)
            response.raise_for_status()
            body = response.json()
            return str(body.get("explanation", ""))
