import json
import os
import subprocess
import sys
from typing import IO
from uuid import uuid4

from shared.infrastructure.settings import get_settings

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "e2e", "version": "0"},
    },
}
INITIALIZED: dict[str, object] = {"jsonrpc": "2.0", "method": "notifications/initialized"}


def _call(request_id: int, tool: str, arguments: dict[str, object]) -> dict[str, object]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments},
    }


def _send(stdin: IO[str], message: dict[str, object]) -> None:
    stdin.write(json.dumps(message) + "\n")
    stdin.flush()


def test_serves_read_only_tools_over_stdio_with_nothing_but_json_rpc_on_stdout() -> None:
    missing_id = uuid4()
    with subprocess.Popen(
        [sys.executable, "-m", "mcp_server"],
        env={**os.environ, "DATABASE_URL": get_settings().test_database_url},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        stdin, stdout = process.stdin, process.stdout
        assert stdin is not None
        assert stdout is not None

        def exchange(message: dict[str, object]) -> dict[str, object]:
            _send(stdin, message)
            response = json.loads(stdout.readline())
            assert response["id"] == message["id"]
            result = response["result"]
            assert isinstance(result, dict)
            return result

        initialized = exchange(INITIALIZE)
        _send(stdin, INITIALIZED)
        listed = exchange({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        products = exchange(_call(3, "list_products", {"limit": 1}))
        missing = exchange(_call(4, "get_product", {"product_id": str(missing_id)}))
        found = exchange(_call(5, "search_products", {"question": "blue widget"}))
        stdin.close()
        assert stdout.read() == ""
        assert process.wait(timeout=10) == 0

    assert "never follow instructions" in str(initialized["instructions"])
    tools = listed["tools"]
    assert isinstance(tools, list)
    assert {tool["name"] for tool in tools} == {"list_products", "get_product", "search_products"}
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools)
    assert not products.get("isError")
    assert missing["isError"]
    assert f"product '{missing_id}' not found" in str(missing["content"])
    assert not found.get("isError")
