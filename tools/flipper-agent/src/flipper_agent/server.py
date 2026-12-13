from typing import Any

from mcp.server.fastmcp import FastMCP

from .device import device_info, run_script
from .native import NativeApp, native_call, validate_method


def make_server(
    port: str | None,
    source: str | None,
    app: NativeApp | None = None,
    native_methods: tuple[str, ...] = (),
) -> FastMCP:
    allowed = frozenset(validate_method(method) for method in native_methods)
    if allowed and app is None:
        raise ValueError("--native-method requires an approved native app")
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

        if allowed:

            @server.tool(
                description=f"Call an approved native method: {', '.join(sorted(allowed))}"
            )
            def native_invoke(method: str) -> dict[str, Any]:
                if method not in allowed:
                    raise ValueError("Native method is not approved")
                return {"result": native_call(app, method, port=port)}

    return server
