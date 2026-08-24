# Security Design Summary

## Authentication

The server runs over Streamable HTTP (see `docs/architecture.md` for the transport
justification) and requires a bearer token on every connection, verified by
`StaticTokenVerifier` (`server.py`). This is a self-contained token check suitable for a
demo/internal deployment; a production version would swap this for `TokenVerifier`
against a real issuer (JWKS-based JWT validation) or `RemoteAuthProvider`/`OAuthProxy` if
the org already runs an OAuth provider — the tool-level authorization logic below would
not need to change, since it only depends on the resulting `AccessToken.scopes`, not on
how the token was issued.

## Least-privilege scope

Two demo tokens exist, each carrying different scopes:

| Token | Scopes |
|---|---|
| `dev-agent-token` | `read:tickets`, `write:tickets` |
| `dev-readonly-token` | `read:tickets` only |

**A real gap was found and fixed while building this**, worth stating plainly rather than
glossing over: `StaticTokenVerifier(required_scopes=["read:tickets"])` only gates whether
a token can connect *at all* — it does **not** restrict which individual tools a connected
client may call. An early version of this server let a read-only token successfully call
the write-scoped `add_ticket_note` tool. The fix (`server.py`, `_require_scope()`) has
every write-scoped tool explicitly call `get_access_token()` and check
`"write:tickets" in token.scopes` before doing anything, raising `ToolError` if the scope
is missing. This is demonstrated live in `client.py`'s "least-privilege demo" and captured
in `demo/session_log.txt`, where a read-only-token client is correctly rejected.

The lesson generalizes: **a connection-level scope check is not a tool-level authorization
check** — assuming otherwise is exactly the kind of gap that would ship silently in a real
MCP server if it isn't tested against the least-privileged credential, not just the most
privileged one.

## Least-privilege for the high-impact action specifically

`close_ticket` requires `write:tickets` *and* a successful client-side elicitation
confirmation — two independent gates, not one. A leaked or over-scoped token alone is not
sufficient to close a ticket unattended; the action still has to be confirmed by whatever
sits on the other end of the client's `elicitation_handler`.

## Error handling without leaking sensitive detail

FastMCP's `mask_error_details=True` (set on the server) converts any *unexpected*
exception into a generic client-facing message, while `ToolError` is always shown
verbatim regardless of that setting. This server deliberately uses both, for different
purposes:

- **`ToolError`** for expected, user-actionable problems (unknown ticket ID, empty
  resolution text, missing scope) — the client should see exactly what's wrong so it (or
  the human behind it) can correct it.
- **A plain exception** for infrastructure-level failures (the simulated backing-store
  timeout in `close_ticket`) — the client sees only a generic failure, never the internal
  detail (a real database hostname, in the simulated case), which is what
  `mask_error_details` is for. Leaking that detail to a client would be an information
  disclosure risk in a real deployment (internal hostnames, driver versions, stack
  traces).

## What's out of scope for this demo, stated explicitly

- No rate limiting or connection throttling is implemented — a production deployment
  behind Streamable HTTP would add this at the reverse-proxy or gateway layer.
- No input sanitization beyond type validation and emptiness checks — `search_tickets`'s
  `query` is used only for a substring match against in-memory data, so it has no
  injection surface here, but a real backing database would need parameterized queries,
  not string interpolation.
- Token storage/rotation is out of scope — the demo tokens are static strings in
  `server.py` for illustration; a real deployment would never hardcode credentials in
  source.
