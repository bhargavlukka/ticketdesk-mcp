"""TicketDesk MCP server -- exposes an internal support-ticket queue over MCP.

Transport: Streamable HTTP (see docs/architecture.md for the justification --
short version: this queue is meant to be one server, built once, reachable by
every team's AI application, not a single local process pair).

Auth: StaticTokenVerifier with two demo tokens carrying different scopes,
demonstrating least-privilege access (see docs/security-summary.md).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from fastmcp.server.dependencies import get_access_token

DATA_DIR = Path(__file__).parent / "data"
TICKETS_PATH = DATA_DIR / "tickets.json"
SLA_POLICY_PATH = DATA_DIR / "sla_policy.md"

# --- Auth: least-privilege token scopes -------------------------------------
# "dev-agent-token" can read and write (needed to add notes / close tickets).
# "dev-readonly-token" can only read -- a client holding it should never be
# able to reach a write-scoped tool. This is the least-privilege demo for the
# security summary.
auth = StaticTokenVerifier(
    tokens={
        "dev-agent-token": {
            "client_id": "support-agent-app",
            "scopes": ["read:tickets", "write:tickets"],
        },
        "dev-readonly-token": {
            "client_id": "readonly-dashboard",
            "scopes": ["read:tickets"],
        },
    },
    required_scopes=["read:tickets"],  # minimum to connect at all
)

# mask_error_details=True: unexpected internal exceptions (e.g. a simulated
# backing-store outage) are converted to a generic message for the client.
# ToolError is always shown verbatim regardless -- it's how we deliberately
# surface a clean, expected validation message (see get_ticket below).
mcp = FastMCP(name="TicketDesk", auth=auth, mask_error_details=True)


def _load_tickets() -> list[dict[str, Any]]:
    with open(TICKETS_PATH, encoding="utf-8") as f:
        return json.load(f)


def _save_tickets(tickets: list[dict[str, Any]]) -> None:
    TICKETS_PATH.write_text(json.dumps(tickets, indent=2), encoding="utf-8")


def _find_ticket(tickets: list[dict[str, Any]], ticket_id: str) -> dict[str, Any] | None:
    return next((t for t in tickets if t["id"] == ticket_id), None)


def _require_scope(scope: str) -> None:
    """Per-tool authorization check. required_scopes on StaticTokenVerifier
    only gates whether a token can connect at all (every token here has at
    least 'read:tickets') -- it does NOT restrict which individual tools a
    connected client may call. Write-scoped tools must check explicitly, or
    a read-only token could call them freely."""
    token = get_access_token()
    if token is None or scope not in token.scopes:
        raise ToolError(f"This action requires the '{scope}' scope, which your token does not have.")


# ---------------------------------------------------------------------------
# Tools (requirement: at least 3)
# ---------------------------------------------------------------------------


@mcp.tool
def search_tickets(query: str, status: str | None = None) -> list[dict[str, Any]]:
    """Search tickets by a keyword match against the subject line, optionally
    filtered to a status ('open' or 'resolved')."""
    tickets = _load_tickets()
    q = query.lower().strip()
    matches = [t for t in tickets if q in t["subject"].lower()]
    if status:
        matches = [t for t in matches if t["status"] == status]
    return matches


@mcp.tool
def get_ticket(ticket_id: str) -> dict[str, Any]:
    """Look up a single ticket by its ID (e.g. 'TICKET-1001')."""
    # Realistic failure mode 1: invalid input (unknown ticket id) -- ToolError
    # is always shown to the client verbatim, giving a clean, actionable
    # message instead of a generic masked error or a raw exception.
    tickets = _load_tickets()
    ticket = _find_ticket(tickets, ticket_id)
    if ticket is None:
        raise ToolError(f"No ticket found with id '{ticket_id}'.")
    return ticket


@mcp.tool
def add_ticket_note(ticket_id: str, note: str) -> dict[str, Any]:
    """Append an internal note to a ticket. Requires the 'write:tickets' scope."""
    _require_scope("write:tickets")
    tickets = _load_tickets()
    ticket = _find_ticket(tickets, ticket_id)
    if ticket is None:
        raise ToolError(f"No ticket found with id '{ticket_id}'.")
    if not note.strip():
        raise ToolError("Note text cannot be empty.")
    ticket["notes"].append({"author": "mcp-client", "text": note, "internal": True})
    _save_tickets(tickets)
    return ticket


@mcp.tool
async def close_ticket(ticket_id: str, resolution: str, ctx: Context) -> dict[str, Any]:
    """Close a ticket with a resolution note. This is a high-impact, hard-to-
    reverse action, so it elicits explicit confirmation before it runs --
    the actual human-in-the-loop check happens on the client side (see
    client.py's elicitation_handler), not just here."""
    _require_scope("write:tickets")

    # Realistic failure mode 2: simulated unreachable backing data source.
    # Checked before the ticket lookup on purpose -- a real outage would
    # happen at the data-access layer regardless of whether the ticket id is
    # valid. Not wrapped in ToolError on purpose -- this exercises
    # mask_error_details instead, so the client sees a generic message, not
    # this internal detail.
    if ticket_id == "TICKET-OUTAGE-TEST":
        raise RuntimeError("Postgres connection to ticket-store-primary timed out after 3 retries")

    tickets = _load_tickets()
    ticket = _find_ticket(tickets, ticket_id)
    if ticket is None:
        raise ToolError(f"No ticket found with id '{ticket_id}'.")
    if not resolution.strip():
        raise ToolError("A resolution note is required to close a ticket.")

    confirmation = await ctx.elicit(
        f"Close {ticket_id} ({ticket['subject']}) with resolution: \"{resolution}\"? "
        "This cannot be undone from this tool.",
        response_type=bool,
    )
    if confirmation.action != "accept" or not confirmation.data:
        return {"status": "cancelled", "ticket_id": ticket_id, "reason": confirmation.action}

    ticket["status"] = "resolved"
    ticket["notes"].append({"author": "mcp-client", "text": f"Closed: {resolution}", "internal": False})
    _save_tickets(tickets)
    return ticket


# ---------------------------------------------------------------------------
# Resources (requirement: at least 2, each addressed by a URI)
# ---------------------------------------------------------------------------


@mcp.resource("ticket://{ticket_id}")
def ticket_resource(ticket_id: str) -> str:
    """A single ticket record, addressed by URI (e.g. ticket://TICKET-1001)."""
    tickets = _load_tickets()
    ticket = _find_ticket(tickets, ticket_id)
    if ticket is None:
        raise ToolError(f"No ticket found with id '{ticket_id}'.")
    return json.dumps(ticket, indent=2)


@mcp.resource("policy://sla")
def sla_policy_resource() -> str:
    """The support team's SLA policy document (a static knowledge-base article)."""
    return SLA_POLICY_PATH.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Prompt (requirement: at least 1 reusable template)
# ---------------------------------------------------------------------------


@mcp.prompt
def triage_ticket(ticket_id: str) -> str:
    """Reusable prompt: triage a ticket by reading its resource, then
    classify severity, suggest an owning team, and draft a first response."""
    return (
        f"Read the ticket at resource ticket://{ticket_id} and the SLA policy "
        f"at resource policy://sla. Then: (1) confirm or revise its priority, "
        f"(2) suggest which team should own it (Auth, Billing, Platform, or "
        f"Product), and (3) draft a concise first response to the requester "
        f"that references the applicable SLA."
    )


if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8931)
