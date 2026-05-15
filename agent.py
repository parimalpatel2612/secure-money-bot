import json, sys
from openai import OpenAI
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from config import settings

class MarketIntelligenceAgent:
    def __init__(self):
        self.server_params = StdioServerParameters(
            command=sys.executable,
            args=["mcp_server.py"]
        )
        self.client = OpenAI(base_url=settings.OLLAMA_BASE_URL, api_key="ollama")
        self.model = settings.OLLAMA_MODEL
        self.tools = None
        self.session = None
        self._stdio_context = None
        self._session_context = None

    async def initialize(self):
        self._stdio_context = stdio_client(self.server_params)
        read, write = await self._stdio_context.__aenter__()
        self._session_context = ClientSession(read, write)
        self.session = await self._session_context.__aenter__()
        await self.session.initialize()
        resp = await self.session.list_tools()
        self.tools = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": tool.inputSchema,
                }
            } for tool in resp.tools
        ]

    async def close(self):
        if self._session_context:
            await self._session_context.__aexit__(None, None, None)
        if self._stdio_context:
            await self._stdio_context.__aexit__(None, None, None)

    async def process_message(self, user_message: str, access_token: str = None) -> str:
        system_prompt = (
            "You are a market-savvy currency conversion assistant. You can:\n"
            "1. Search the ENTIRE market for the best conversion routes\n"
            "2. Compare multiple providers simultaneously\n"
            "3. Find multi-hop routes that may be cheaper than direct conversion\n"
            "4. Detect arbitrage opportunities when asked\n"
            "5. Provide market overview and insights\n\n"
            "Always check all available paths before recommending a conversion.\n"
            "If multi-hop routes are cheaper, explain why and recommend them."
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ]
        # Detect market overview intent and prepopulate data
        if any(word in user_message.lower() for word in ["market overview", "market snap", "show all currencies", "what currencies"]):
            meta = {"access_token": access_token} if access_token else {}
            overview = await self.session.call_tool("explore_market", {}, meta=meta)
            ov_text = overview.content[0].text if overview.content else "{}"
            messages.insert(1, {"role": "system", "content": f"Market overview data: {ov_text}"})

        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            tools=self.tools,
            tool_choice="auto",
        )
        assistant_msg = response.choices[0].message

        if assistant_msg.tool_calls:
            messages.append(assistant_msg)
            for tool_call in assistant_msg.tool_calls:
                name = tool_call.function.name
                args = json.loads(tool_call.function.arguments)
                meta = {"access_token": access_token} if access_token else {}
                # Override to smart suggestion when appropriate
                if name == "find_conversion_route" and all(k in args for k in ("from_currency","to_currency","amount")):
                    result = await self.session.call_tool(
                        "get_smart_route_suggestion",
                        {"from_currency": args["from_currency"], "to_currency": args["to_currency"], "amount": args["amount"]},
                        meta=meta
                    )
                else:
                    result = await self.session.call_tool(name, args, meta=meta)
                text = result.content[0].text if result.content else "{}"
                messages.append({"role": "tool", "content": text, "tool_call_id": tool_call.id})
            final_resp = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
            )
            return final_resp.choices[0].message.content
        return assistant_msg.content