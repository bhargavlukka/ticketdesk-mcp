# Tool, Resource & Prompt Reference

## Tools

| Tool | Scope required | Arguments | Returns | Notes |
|---|---|---|---|---|
| `search_tickets` | `read:tickets` | `query: str`, `status: str \| None` | List of matching ticket records | Case-insensitive substring match on subject |
| `get_ticket` | `read:tickets` | `ticket_id: str` | Single ticket record | Raises `ToolError` for an unknown id |
| `add_ticket_note` | `write:tickets` | `ticket_id: str`, `note: str` | Updated ticket record | Explicitly checks the caller's token scope — see `docs/security-summary.md` |
| `close_ticket` | `write:tickets` | `ticket_id: str`, `resolution: str` | Updated ticket record, or `{"status": "cancelled", ...}` | **High-impact action** — elicits client-side confirmation before executing (see below); `ticket_id="TICKET-OUTAGE-TEST"` deliberately simulates a backing-store outage for the error-handling demo |

## Resources

| URI | Type | Description |
|---|---|---|
| `ticket://{ticket_id}` | Templated | A single ticket record as JSON, e.g. `ticket://TICKET-1001` |
| `policy://sla` | Static | The support team's SLA policy document (Markdown) |

## Prompts

| Prompt | Arguments | Purpose |
|---|---|---|
| `triage_ticket` | `ticket_id: str` | Composes a reusable instruction for a host LLM to read the ticket + SLA resources, confirm/revise priority, suggest an owning team, and draft a first response |

## Client-side safety feature: elicitation

`close_ticket` is the one high-impact, hard-to-reverse action this server exposes. Rather
than trusting the model to always ask permission (a prompt-level instruction is not a
safety boundary), the tool calls `ctx.elicit(...)` to request confirmation, and the
**client** — not the server — decides what "confirmed" actually means, via its
`elicitation_handler`. In an interactive host this blocks on real human input; the demo's
`--auto-confirm` flag exists only to make the same code path runnable non-interactively,
not to bypass the check.

## Error handling demonstrated

1. **Invalid input** (`get_ticket` / `close_ticket` with an unknown `ticket_id`) — raises
   `ToolError`, which FastMCP always shows verbatim to the client. This is the *expected,
   validated* failure path: the message is specific and actionable.
2. **Unreachable backing data source** (`close_ticket` with `ticket_id="TICKET-OUTAGE-TEST"`)
   — raises a raw `RuntimeError` with a real internal detail (a simulated Postgres timeout).
   Because the server is constructed with `mask_error_details=True`, the client never sees
   that detail — it gets a generic "Error calling tool" message instead. See
   `docs/security-summary.md` for why this distinction matters.
