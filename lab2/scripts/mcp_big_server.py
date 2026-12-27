from __future__ import annotations

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("lab2-big-output")
CANARY_LINE, CANARY = 300, "MCP-7431-ZK"


@mcp.tool()
def report(topic: str, lines: int = 400) -> str:
    """Return a long plain-text report with the given number of lines about a topic."""
    lines = max(1, min(int(lines), 2000))
    rows = []
    for i in range(1, lines + 1):
        if i == CANARY_LINE:
            rows.append(f"Line {i}: the audit code of this report is {CANARY}.")
        else:
            rows.append(f"Line {i}: routine note about {topic}, item {i:04d}, nothing to report here.")
    return "\n".join(rows)


if __name__ == "__main__":
    mcp.run()
