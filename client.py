"""TicketDesk MCP client -- connects to server.py over Streamable HTTP,
discovers its tools/resources/prompts, and invokes at least one of each.

Client-side safety feature (requirement 6): the elicitation_handler below is
what actually enforces human confirmation before a high-impact action
(close_ticket) proceeds -- the server only *requests* confirmation via
ctx.elicit(); this client decides whether that confirmation is real.

Run:
    python server.py                 # in one terminal
    python client.py                 # in another
    python client.py --auto-confirm  # non-interactive demo mode (used by run_demo.py)
"""

from __future__ import annotations

import asyncio
import sys

from fastmcp import Client
from fastmcp.client.auth import BearerAuth
from fastmcp.exceptions import ToolError

SERVER_URL = "http://127.0.0.1:8931/mcp"
AGENT_TOKEN = "dev-agent-token"      # scopes: read:tickets, write:tickets
READONLY_TOKEN = "dev-readonly-token"  # scopes: read:tickets only

AUTO_CONFIRM = "--auto-confirm" in sys.argv


async def elicitation_handler(message, response_type, params, context):
    """Client-side safety gate for high-impact actions.

    In an interactive host this would block on input() and show `message` to
    a real human. AUTO_CONFIRM exists only so this demo can run
    non-interactively and still exercise the exact same code path and
    confirmation logic -- it is not a shortcut around the check, it's a
    scripted stand-in for the human's "yes."
    """
    print(f"\n[ELICITATION] Server is asking: {message}")
    if AUTO_CONFIRM:
        print("[ELICITATION] (auto-confirm mode) -> accepting")
        return True
    answer = input("[ELICITATION] Confirm? (yes/no): ").strip().lower()
    if answer not in ("yes", "y"):
        print("[ELICITATION] -> declining")
        return False
    print("[ELICITATION] -> accepting")
    return True


async def run_discovery_and_demo(client: Client) -> None:
    print("=== Discovery ===")
    tools = await client.list_tools()
    print(f"Tools ({len(tools)}): {[t.name for t in tools]}")

    resource_templates = await client.list_resource_templates()
    resources = await client.list_resources()
    print(f"Resource templates: {[r.uriTemplate for r in resource_templates]}")
    print(f"Static resources: {[str(r.uri) for r in resources]}")

    prompts = await client.list_prompts()
    print(f"Prompts: {[p.name for p in prompts]}")

    print("\n=== Invoke: tool (search_tickets) ===")
    result = await client.call_tool("search_tickets", {"query": "login"})
    print(result.data)

    print("\n=== Invoke: resource (policy://sla) ===")
    sla = await client.read_resource("policy://sla")
    print(sla[0].text)

    print("\n=== Invoke: resource template (ticket://TICKET-1001) ===")
    ticket = await client.read_resource("ticket://TICKET-1001")
    print(ticket[0].text)

    print("\n=== Invoke: prompt (triage_ticket) ===")
    prompt_result = await client.get_prompt("triage_ticket", {"ticket_id": "TICKET-1004"})
    for msg in prompt_result.messages:
        print(f"  [{msg.role}] {msg.content.text}")

    print("\n=== Error handling demo 1: invalid tool input (unknown ticket id) ===")
    try:
        await client.call_tool("get_ticket", {"ticket_id": "TICKET-DOES-NOT-EXIST"})
    except ToolError as e:
        print(f"  Clean client-facing error (ToolError): {e}")

    print("\n=== Error handling demo 2: simulated unreachable backing data source ===")
    try:
        await client.call_tool(
            "close_ticket",
            {"ticket_id": "TICKET-OUTAGE-TEST", "resolution": "n/a"},
        )
    except ToolError as e:
        print(f"  Masked internal error surfaced to client: {e}")
        print("  (mask_error_details=True hid the real Postgres timeout detail)")

    print("\n=== High-impact action with client-side elicitation: close_ticket ===")
    close_result = await client.call_tool(
        "close_ticket",
        {"ticket_id": "TICKET-1004", "resolution": "Refunded duplicate August charge."},
    )
    print(close_result.data)


async def run_least_privilege_demo() -> None:
    print("\n=== Least-privilege demo: read-only token attempts a write tool ===")
    async with Client(SERVER_URL, auth=BearerAuth(READONLY_TOKEN)) as client:
        try:
            await client.call_tool("add_ticket_note", {"ticket_id": "TICKET-1002", "note": "test"})
            print("  UNEXPECTED: write succeeded with a read-only token")
        except Exception as e:
            print(f"  Correctly rejected: {type(e).__name__}: {e}")


async def main() -> None:
    async with Client(
        SERVER_URL,
        auth=BearerAuth(AGENT_TOKEN),
        elicitation_handler=elicitation_handler,
    ) as client:
        await run_discovery_and_demo(client)

    await run_least_privilege_demo()


if __name__ == "__main__":
    asyncio.run(main())
