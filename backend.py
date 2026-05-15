from sqlalchemy import select
from sqlalchemy.orm import selectinload
from database import AsyncSessionLocal, UserDB, WalletBalanceDB, TradeDB, TradeStatus
from router import market_router

async def get_wallet_balance(telegram_id: int) -> dict:
    async with AsyncSessionLocal() as session:
        # Eagerly load wallet_balances so no lazy load occurs later
        result = await session.execute(
            select(UserDB)
            .where(UserDB.telegram_id == telegram_id)
            .options(selectinload(UserDB.wallet_balances))
        )
        user = result.scalar_one_or_none()
        if not user:
            return {"success": False, "message": "User not found"}
        balances = [
            {"currency": wb.currency, "balance": wb.balance}
            for wb in user.wallet_balances
        ]
        return {"success": True, "balances": balances}


async def create_trade(
    telegram_id: int,
    from_currency: str,
    to_currency: str,
    amount: float,
    provider: str = None,
) -> dict:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserDB)
            .where(UserDB.telegram_id == telegram_id)
            .options(selectinload(UserDB.wallet_balances))
        )
        user = result.scalar_one_or_none()
        if not user:
            return {"success": False, "message": "User not found"}

        from_bal = next(
            (wb for wb in user.wallet_balances if wb.currency == from_currency),
            None,
        )
        if not from_bal or from_bal.balance < amount:
            return {"success": False, "message": "Insufficient balance"}

        # Find the best route using the market router
        paths = await market_router.find_all_paths(
            from_currency, to_currency, amount, user.role.value
        )
        if not paths:
            return {"success": False, "message": "No conversion route available"}

        selected = None
        if provider:
            for p in paths:
                if provider in p.providers:
                    selected = p
                    break
            if not selected:
                return {"success": False, "message": f"No route with provider {provider}"}
        else:
            selected = paths[0]  # best route

        effective = selected.total_effective_amount

        # Update balances
        from_bal.balance -= amount
        to_bal = next(
            (wb for wb in user.wallet_balances if wb.currency == to_currency),
            None,
        )
        if to_bal:
            to_bal.balance += effective
        else:
            session.add(
                WalletBalanceDB(
                    user_id=user.id, currency=to_currency, balance=effective
                )
            )

        trade = TradeDB(
            user_id=user.id,
            from_currency=from_currency,
            to_currency=to_currency,
            amount=amount,
            effective_amount=effective,
            provider=selected.providers[0],
            status=TradeStatus.executed,
        )
        session.add(trade)
        await session.commit()
        return {
            "success": True,
            "trade_id": trade.id,
            "effective_amount": effective,
        }


async def execute_transfer(
    telegram_id: int,
    from_currency: str,
    to_currency: str,
    amount: float,
) -> dict:
    return await create_trade(telegram_id, from_currency, to_currency, amount)


async def get_trade_status(trade_id: int) -> dict:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(TradeDB).where(TradeDB.id == trade_id)
        )
        trade = result.scalar_one_or_none()
        if not trade:
            return {"success": False, "message": "Trade not found"}
        return {
            "success": True,
            "trade_id": trade.id,
            "status": trade.status.value,
            "effective_amount": trade.effective_amount,
        }