import asyncio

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
