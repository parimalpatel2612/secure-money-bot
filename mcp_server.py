from mcp.server.fastmcp import FastMCP, Context
from auth import auth_manager
from backend import get_wallet_balance, execute_transfer, create_trade, get_trade_status
from router import market_router
from database import AsyncSessionLocal, UserDB
from sqlalchemy import select

mcp = FastMCP("MoneyBot")

def require_auth(permission: str):
    def decorator(func):
        async def wrapper(ctx: Context, **kwargs):
            meta = ctx.request_context.meta if ctx.request_context else None
            token = meta.get("access_token") if meta else None
            if not token:
                return {"error": "Authentication required. Please /login first."}
            payload = auth_manager.validate_token(token)
            if not payload:
                return {"error": "Invalid or expired token. Please /login again."}
            role = payload.get("role")
            if not auth_manager.has_permission(role, permission):
                return {"error": "Insufficient permissions."}
            kwargs["telegram_id"] = int(payload["sub"])
            return await func(ctx, **kwargs)
        return wrapper
    return decorator

# Public tools
@mcp.tool()
async def register_user(username: str, pin: str, telegram_id: int) -> dict:
    return await auth_manager.register_user(telegram_id, username, pin)

@mcp.tool()
async def login_user(telegram_id: int, pin: str) -> dict:
    return await auth_manager.login_user(telegram_id, pin)

# Protected tools
@mcp.tool()
@require_auth("view_balance")
async def get_wallet_balance(ctx: Context, telegram_id: int = None) -> dict:
    return await get_wallet_balance(telegram_id)

@mcp.tool()
@require_auth("create_trade")
async def book_trade(ctx: Context, from_currency: str, to_currency: str, amount: float, provider: str = None, telegram_id: int = None) -> dict:
    return await create_trade(telegram_id, from_currency, to_currency, amount, provider)

@mcp.tool()
@require_auth("execute_transfer")
async def execute_transfer(ctx: Context, from_currency: str, to_currency: str, amount: float, telegram_id: int = None) -> dict:
    return await execute_transfer(telegram_id, from_currency, to_currency, amount)

@mcp.tool()
@require_auth("view_routes")
async def find_conversion_route(ctx: Context, from_currency: str, to_currency: str, amount: float, telegram_id: int = None) -> dict:
    async with AsyncSessionLocal() as session:
        user = await session.get(UserDB, telegram_id)
        role = user.role.value if user else "user"
    paths = await market_router.find_all_paths(from_currency, to_currency, amount, role)
    return {
        "routes": [
            {
                "path": p.path_description,
                "effective_amount": p.total_effective_amount,
                "fee_percent": p.total_fee_percent,
                "hops": p.hops,
            } for p in paths[:5]
        ]
    }

@mcp.tool()
@require_auth("view_routes")
async def get_smart_route_suggestion(ctx: Context, from_currency: str, to_currency: str, amount: float, telegram_id: int = None) -> dict:
    async with AsyncSessionLocal() as session:
        user = await session.get(UserDB, telegram_id)
        role = user.role.value if user else "user"
    return await market_router.smart_route_suggestion(from_currency, to_currency, amount, role)

@mcp.tool()
@require_auth("view_routes")
async def explore_market(ctx: Context, telegram_id: int = None) -> dict:
    return await market_router.get_market_overview()

@mcp.tool()
@require_auth("view_balance")
async def get_trade_status(ctx: Context, trade_id: int, telegram_id: int = None) -> dict:
    return await get_trade_status(trade_id)

if __name__ == "__main__":
    mcp.run()