# Architecture & Transport Choice

See the diagram in the top-level `README.md` for the full host/client/server/transport
view. This document covers the transport justification the brief asks for.

## Transport: Streamable HTTP (not stdio)

**Chosen: Streamable HTTP.** `server.py` runs `mcp.run(transport="http", ...)`, and
`client.py` connects via `http://127.0.0.1:8931/mcp` (bound to localhost for this demo;
a real deployment would bind to a network interface behind TLS/a reverse proxy).

**Why, for this scenario specifically:** the brief frames the target pattern as "one
server, built once, usable by every MCP-aware client that connects to it" — a support
ticket queue is exactly the kind of internal capability multiple teams' tools would want
to reach concurrently (a support dashboard, an internal chatbot, an on-call agent), not a
single local process pair. stdio ties the server's lifetime to one client process on one
machine — it has no meaningful notion of "many clients, one shared server." Streamable
HTTP does: the server is a long-running network service, clients connect and disconnect
independently, and authentication (bearer tokens, see `docs/security-summary.md`) is
meaningful in a way it wouldn't need to be for a same-machine stdio pipe.

**Trade-off acknowledged:** stdio would have been simpler for a pure local-development
tool (no port binding, no auth needed since the OS process boundary is the trust boundary)
and remains the right choice for, e.g., a personal CLI tool wrapping local files. That's
not this scenario — a shared internal capability is the explicit premise of the brief, so
the added complexity of HTTP transport + token auth is buying something this specific use
case actually needs, not complexity for its own sake.
