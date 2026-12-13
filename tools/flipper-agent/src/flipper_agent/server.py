from typing import Any

from mcp.server.fastmcp import FastMCP

from .device import device_info, run_script


def make_server(port: str | None, source: str | None) -> FastMCP:
    server = FastMCP("flipper-agent")

    @server.tool()
    def flipper_info() -> dict[str, str]:
        """Read the connected Flipper Zero's firmware and API version."""
        return device_info(port)

    if source is not None:

        @server.tool()
        def flipper_run(input: dict[str, Any]) -> dict[str, Any]:
            """Run the operator-selected JavaScript function with JSON input."""
            return {"result": run_script(source, input, port=port)}

    return server
