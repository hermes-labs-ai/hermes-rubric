"""Replay at the SDK request boundary. No server, network or model."""
import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from mcp import ClientSession, types


async def main():
    trace = json.loads(Path(__file__).with_name("traces.json").read_text())[0]
    temperature, humidity = trace["tools"]
    reading = trace["cases"][0]
    temperature["outputSchema"] = {
        "type": "object",
        "properties": {"celsius": {"type": "number"}},
        "required": ["celsius"],
    }

    for label, extra in [
        ("valid", {"structuredContent": {"celsius": 17}}),
        ("missing", {}),
        ("wrong type", {"structuredContent": {"celsius": "17"}}),
    ]:
        result = types.CallToolResult.model_validate({**reading["result"]["result"], **extra})

        async def reply(request, *args, **kwargs):
            if isinstance(request, types.CallToolRequest):
                return result
            assert isinstance(request, types.ListToolsRequest)
            if request.params and request.params.cursor == "more":
                return types.ListToolsResult.model_validate({"tools": [temperature]})
            return types.ListToolsResult.model_validate({"tools": [humidity], "nextCursor": "more"})

        client = ClientSession(dispatcher=Mock())
        client.send_request = AsyncMock(side_effect=reply)
        for phase in ("cold", "both pages"):
            if phase == "both pages":
                first = await client.list_tools()
                await client.list_tools(params=types.PaginatedRequestParams(cursor=first.next_cursor))
            try:
                await client.call_tool(reading["tool"], reading["arguments"])
                print(label, phase, "accepted")
            except RuntimeError as error:
                if label == "valid" or "structured content" not in str(error):
                    raise
                print(label, phase, str(error).splitlines()[0])


if __name__ == "__main__":
    asyncio.run(main())
