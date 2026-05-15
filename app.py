import asyncio
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from auth import auth_manager
from backend import get_wallet_balance, execute_transfer, create_trade
from agent import MarketIntelligenceAgent
from config import settings
from database import init_db

agent = MarketIntelligenceAgent()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Welcome to MoneyBot! Use /help for commands.")

async def register_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if len(args) < 2:
        await update.message.reply_text("Usage: /register <username> <pin>")
        return
    username, pin = args[0], args[1]
    tg_id = update.effective_user.id
    result = await auth_manager.register_user(tg_id, username, pin)
    await update.message.reply_text(result["message"])

async def login_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if len(args) < 1:
        await update.message.reply_text("Usage: /login <pin>")
        return
    pin = args[0]
    tg_id = update.effective_user.id
    result = await auth_manager.login_user(tg_id, pin)
    if result["success"]:
        await update.message.reply_text("Login successful!")
    else:
        await update.message.reply_text(result["message"])

async def balance_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_id = update.effective_user.id
    token = auth_manager.get_token_for_user(tg_id)
    if not token:
        await update.message.reply_text("Please /login first.")
        return
    result = await get_wallet_balance(tg_id)
    if result["success"]:
        lines = [f"{b['currency']}: {b['balance']}" for b in result["balances"]]
        await update.message.reply_text("Balances:\n" + "\n".join(lines))
    else:
        await update.message.reply_text(result["message"])

async def transfer_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_id = update.effective_user.id
    if not auth_manager.get_token_for_user(tg_id):
        await update.message.reply_text("Please /login first.")
        return
    args = context.args
    if len(args) < 3:
        await update.message.reply_text("Usage: /transfer <from> <to> <amount>")
        return
    try:
        from_c, to_c, amount = args[0], args[1], float(args[2])
    except ValueError:
        await update.message.reply_text("Invalid amount.")
        return
    result = await execute_transfer(tg_id, from_c, to_c, amount)
    if result["success"]:
        await update.message.reply_text(f"Transfer done. You received {result['effective_amount']:.2f} {to_c} (trade ID: {result['trade_id']})")
    else:
        await update.message.reply_text(result["message"])

async def trade_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_id = update.effective_user.id
    if not auth_manager.get_token_for_user(tg_id):
        await update.message.reply_text("Please /login first.")
        return
    args = context.args
    if len(args) < 4:
        await update.message.reply_text("Usage: /trade <from> <to> <amount> <provider>")
        return
    try:
        from_c, to_c, amount, provider = args[0], args[1], float(args[2]), args[3]
    except ValueError:
        await update.message.reply_text("Invalid amount.")
        return
    result = await create_trade(tg_id, from_c, to_c, amount, provider)
    if result["success"]:
        await update.message.reply_text(f"Trade executed. Received {result['effective_amount']:.2f} {to_c} via {provider}")
    else:
        await update.message.reply_text(result["message"])

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "/register <username> <pin> - Create account\n"
        "/login <pin> - Log in\n"
        "/balance - Show wallet\n"
        "/transfer <from> <to> <amount> - Best-route transfer\n"
        "/trade <from> <to> <amount> <provider> - Use specific provider\n"
        "/help - This help\n\n"
        "You can also type anything to ask the AI agent (must be logged in).\n"
        "Try: 'show me all routes from USD to PHP for 5000' or 'market overview'."
    )
    await update.message.reply_text(text)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_id = update.effective_user.id
    token = auth_manager.get_token_for_user(tg_id)
    if not token:
        await update.message.reply_text("Please /login first.")
        return
    user_text = update.message.text
    try:
        reply = await agent.process_message(user_text, access_token=token)
        await update.message.reply_text(reply)
    except Exception as e:
        await update.message.reply_text(f"Agent error: {e}")

async def startup(app=None):
    """Called after the bot is set up, before polling."""
    await init_db()
    await agent.initialize()

async def shutdown(app=None):
    """Called on application shutdown."""
    await agent.close()

def main():
    app = Application.builder().token(settings.TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("register", register_cmd))
    app.add_handler(CommandHandler("login", login_cmd))
    app.add_handler(CommandHandler("balance", balance_cmd))
    app.add_handler(CommandHandler("transfer", transfer_cmd))
    app.add_handler(CommandHandler("trade", trade_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    # Link startup/shutdown functions
    app.post_init = startup
    app.post_shutdown = shutdown

    # Run the bot
    app.run_polling()

if __name__ == "__main__":
    main()