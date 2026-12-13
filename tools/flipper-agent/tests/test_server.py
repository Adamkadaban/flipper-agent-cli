import asyncio
from unittest.mock import Mock

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from flipper_agent import server


def test_mcp_script_must_be_selected_at_startup(monkeypatch):
    async def exercise():
        read_only = server.make_server(None, None)
        assert [tool.name for tool in await read_only.list_tools()] == ["flipper_info"]

        calls = []

        def capture(source, args, *, port):
            calls.append((source, args, port))
            return args

        monkeypatch.setattr(server, "run_script", capture)
        configured = server.make_server("/dev/example", "reviewed code")
        await configured.call_tool("flipper_run", {"input": {"source": "not executable"}})
        assert calls == [("reviewed code", {"source": "not executable"}, "/dev/example")]

    asyncio.run(exercise())


def test_native_methods_are_opt_in_and_checked_before_dispatch(monkeypatch):
    async def exercise():
        app = Mock()
        call = Mock(return_value=123)
        monkeypatch.setattr(server, "native_call", call)
        default = server.make_server(None, None, app)
        assert "native_invoke" not in {tool.name for tool in await default.list_tools()}
        configured = server.make_server(None, None, app, ("sample",))
        with pytest.raises(ToolError, match="not approved"):
            await configured.call_tool("native_invoke", {"method": "other"})
        call.assert_not_called()
        await configured.call_tool("native_invoke", {"method": "sample"})
        call.assert_called_once_with(app, "sample", port=None)

    asyncio.run(exercise())
