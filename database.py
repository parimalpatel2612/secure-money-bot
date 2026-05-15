import enum
from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Float, DateTime, Enum, ForeignKey, Boolean
)
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import select

from config import settings

Base = declarative_base()

class UserRole(str, enum.Enum):
    user = "user"
    verified_user = "verified_user"
    trader = "trader"
    admin = "admin"

class TradeStatus(str, enum.Enum):
    pending = "pending"
    executed = "executed"
    failed = "failed"

class UserDB(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    telegram_id = Column(Integer, unique=True, nullable=False)
    username = Column(String, nullable=True)
    pin_hash = Column(String, nullable=False)
    role = Column(Enum(UserRole), default=UserRole.user)
    failed_attempts = Column(Integer, default=0)
    locked_until = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    wallet_balances = relationship("WalletBalanceDB", back_populates="user", cascade="all, delete-orphan")

class WalletBalanceDB(Base):
    __tablename__ = "wallet_balances"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    currency = Column(String, nullable=False)
    balance = Column(Float, default=0.0)
    user = relationship("UserDB", back_populates="wallet_balances")

class TradeDB(Base):
    __tablename__ = "trades"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    from_currency = Column(String, nullable=False)
    to_currency = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    rate = Column(Float, default=0.0)
    fee = Column(Float, default=0.0)
    effective_amount = Column(Float, nullable=False)
    provider = Column(String, nullable=False)
    status = Column(Enum(TradeStatus), default=TradeStatus.pending)
    created_at = Column(DateTime, default=datetime.utcnow)
    user = relationship("UserDB")

class SessionDB(Base):
    __tablename__ = "sessions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token_jti = Column(String, unique=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    user = relationship("UserDB")

class AuditLogDB(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String, nullable=False)
    details = Column(String, nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)

# ---------- New Market Models ----------
class ServiceProviderDB(Base):
    __tablename__ = "service_providers"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    code = Column(String, unique=True, nullable=False)
    api_endpoint = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class ConversionRateDB(Base):
    __tablename__ = "conversion_rates"
    id = Column(Integer, primary_key=True)
    provider_id = Column(Integer, ForeignKey("service_providers.id"), nullable=False)
    from_currency = Column(String, nullable=False)
    to_currency = Column(String, nullable=False)
    rate = Column(Float, nullable=False)
    fee_percent = Column(Float, default=0.0)
    min_amount = Column(Float, default=0.0)
    max_amount = Column(Float, default=1000000.0)
    min_amount_currency = Column(String, nullable=True)
    max_amount_currency = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    valid_from = Column(DateTime, default=datetime.utcnow)
    valid_until = Column(DateTime, nullable=True)
    priority = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    provider = relationship("ServiceProviderDB", backref="rates")

class UserProviderTierDB(Base):
    __tablename__ = "user_provider_tiers"
    id = Column(Integer, primary_key=True)
    user_role = Column(String, nullable=False)
    provider_id = Column(Integer, ForeignKey("service_providers.id"), nullable=False)
    discount_percent = Column(Float, default=0.0)
    is_active = Column(Boolean, default=True)
    provider = relationship("ServiceProviderDB")

# Async engine
engine = create_async_engine(settings.DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        from auth import hash_pin

        # Seed demo user
        result = await session.execute(select(UserDB).where(UserDB.telegram_id == 123456789))
        user = result.scalar_one_or_none()
        if not user:
            pin_hash = hash_pin("1234")
            new_user = UserDB(
                telegram_id=123456789,
                username="user_demo_001",
                pin_hash=pin_hash,
                role=UserRole.verified_user,
            )
            session.add(new_user)
            await session.flush()
            session.add_all([
                WalletBalanceDB(user_id=new_user.id, currency="USD", balance=50000.0),
                WalletBalanceDB(user_id=new_user.id, currency="USDT", balance=25000.0),
            ])
            await session.commit()

        # Seed service providers
        providers_seed = [
            {"name": "RampX", "code": "rampx"},
            {"name": "LocalPHP", "code": "localphp"},
            {"name": "DirectFx", "code": "directfx"},
            {"name": "EuroEx", "code": "euroex"},
            {"name": "EuroDigi", "code": "eurodigi"},
            {"name": "EuroPHP", "code": "europhp"},
        ]
        provider_ids = {}
        for p in providers_seed:
            result = await session.execute(
                select(ServiceProviderDB).where(ServiceProviderDB.code == p["code"])
            )
            existing = result.scalar_one_or_none()
            if not existing:
                provider = ServiceProviderDB(name=p["name"], code=p["code"])
                session.add(provider)
                await session.flush()
                provider_ids[p["code"]] = provider.id
            else:
                provider_ids[p["code"]] = existing.id

        # Seed conversion rates (if not exist)
        rates_seed = [
            ("rampx", "USD", "USDT", 1.0, 0.5, 10, 100000),
            ("rampx", "USDT", "USD", 1.0, 0.5, 10, 100000),
            ("localphp", "USDT", "PHP", 55.0, 1.0, 100, 500000),
            ("localphp", "PHP", "USDT", 0.01818, 1.0, 1000, 1000000),
            ("directfx", "USD", "PHP", 55.5, 1.5, 10, 500000),
            ("directfx", "PHP", "USD", 0.01802, 1.5, 1000, 1000000),
            ("euroex", "EUR", "USD", 1.1, 0.8, 10, 100000),
            ("euroex", "USD", "EUR", 0.909, 0.8, 10, 100000),
            ("eurodigi", "EUR", "USDT", 1.09, 1.0, 10, 100000),
            ("eurodigi", "USDT", "EUR", 0.917, 1.0, 10, 100000),
            ("europhp", "EUR", "PHP", 60.0, 1.2, 100, 500000),
            ("europhp", "PHP", "EUR", 0.01667, 1.2, 1000, 1000000),
        ]
        for code, f, t, rate, fee, min_amt, max_amt in rates_seed:
            pid = provider_ids.get(code)
            if not pid:
                continue
            result = await session.execute(
                select(ConversionRateDB).where(
                    ConversionRateDB.provider_id == pid,
                    ConversionRateDB.from_currency == f,
                    ConversionRateDB.to_currency == t,
                )
            )
            if not result.scalar_one_or_none():
                session.add(ConversionRateDB(
                    provider_id=pid,
                    from_currency=f, to_currency=t,
                    rate=rate, fee_percent=fee,
                    min_amount=min_amt, max_amount=max_amt,
                ))

        # Seed user tier discounts
        tiers_seed = [
            ("verified_user", "rampx", 10.0),
            ("trader", "rampx", 25.0),
            ("trader", "directfx", 15.0),
            ("admin", "rampx", 50.0),
        ]
        for role, code, discount in tiers_seed:
            pid = provider_ids.get(code)
            if not pid:
                continue
            result = await session.execute(
                select(UserProviderTierDB).where(
                    UserProviderTierDB.user_role == role,
                    UserProviderTierDB.provider_id == pid,
                )
            )
            if not result.scalar_one_or_none():
                session.add(UserProviderTierDB(
                    user_role=role, provider_id=pid, discount_percent=discount
                ))

        await session.commit()