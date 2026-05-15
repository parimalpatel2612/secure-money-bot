import bcrypt
from datetime import datetime, timedelta
from config import settings
from database import AsyncSessionLocal, UserDB
from sqlalchemy import select
from jwt_handler import create_access_token, decode_access_token

def hash_pin(pin: str) -> str:
    return bcrypt.hashpw(pin.encode(), bcrypt.gensalt()).decode()

def verify_pin(pin: str, hashed: str) -> bool:
    return bcrypt.checkpw(pin.encode(), hashed.encode())

class AuthManager:
    def __init__(self):
        self.user_sessions = {}  # telegram_id -> JWT

    async def register_user(self, telegram_id: int, username: str, pin: str) -> dict:
        async with AsyncSessionLocal() as session:
            result = await session.execute(select(UserDB).where(UserDB.telegram_id == telegram_id))
            if result.scalar_one_or_none():
                return {"success": False, "message": "User already registered."}
            user = UserDB(telegram_id=telegram_id, username=username, pin_hash=hash_pin(pin))
            session.add(user)
            await session.commit()
            return {"success": True, "message": "Registration successful."}

    async def login_user(self, telegram_id: int, pin: str) -> dict:
        async with AsyncSessionLocal() as session:
            result = await session.execute(select(UserDB).where(UserDB.telegram_id == telegram_id))
            user = result.scalar_one_or_none()
            if not user:
                return {"success": False, "message": "User not found."}
            if user.locked_until and user.locked_until > datetime.utcnow():
                return {"success": False, "message": f"Account locked until {user.locked_until}."}
            if not verify_pin(pin, user.pin_hash):
                user.failed_attempts += 1
                if user.failed_attempts >= settings.LOCKOUT_MAX_ATTEMPTS:
                    user.locked_until = datetime.utcnow() + timedelta(minutes=settings.LOCKOUT_DURATION_MINUTES)
                await session.commit()
                return {"success": False, "message": "Invalid PIN."}
            user.failed_attempts = 0
            user.locked_until = None
            await session.commit()
            token_data = {"sub": str(user.telegram_id), "role": user.role.value}
            token = create_access_token(token_data)
            self.user_sessions[telegram_id] = token
            return {"success": True, "token": token, "role": user.role.value}

    def get_token_for_user(self, telegram_id: int) -> str | None:
        return self.user_sessions.get(telegram_id)

    def validate_token(self, token: str) -> dict | None:
        try:
            return decode_access_token(token)
        except Exception:
            return None

    PERMISSIONS = {
        "view_balance":     ["user", "verified_user", "trader", "admin"],
        "view_routes":      ["user", "verified_user", "trader", "admin"],
        "create_trade":     ["verified_user", "trader", "admin"],
        "execute_transfer": ["user", "verified_user", "trader", "admin"],
        "manage_users":     ["admin"],
    }

    @staticmethod
    def has_permission(role: str, permission: str) -> bool:
        return role in AuthManager.PERMISSIONS.get(permission, [])

auth_manager = AuthManager()