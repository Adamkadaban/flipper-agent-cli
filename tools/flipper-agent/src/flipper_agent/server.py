from typing import Any

from mcp.server.fastmcp import FastMCP

from .device import device_info, run_script
from .native import NativeApp, native_call


def make_server(port: str | None, source: str | None, app: NativeApp | None = None) -> FastMCP:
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

    if app is not None:

        @server.tool()
        def native_describe() -> dict[str, Any]:
            """Query the operator-approved native app's description."""
            return {"result": native_call(app, "describe", port=port)}

        @server.tool()
        def native_status() -> dict[str, Any]:
            """Read status from the operator-approved native app."""
            return {"result": native_call(app, "status", port=port)}

    return server
