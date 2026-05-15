# MoneyBot – Local Multi‑Currency AI Trading Bot

A production‑ready Telegram bot for money movement and trading, running entirely locally. It uses a local LLM (via Ollama), the Model Context Protocol (MCP) for tool integration, JWT authentication, and a market‑aware routing engine that discovers **all possible conversion paths** (up to 3 hops) across multiple providers.

**No cloud LLM, no external APIs (except Telegram) – everything stays on your machine.**

## Features

- **Telegram Bot** with `/register`, `/login`, `/balance`, `/transfer`, `/trade`, `/help`
- **Natural language AI agent** – ask anything like *“show me all routes from USD to PHP for 5000”*
- **Multi‑hop currency routing** – BFS across a dynamic market graph with user‑specific fee discounts
- **Market intelligence** – market overview, arbitrage detection, provider comparison
- **Secure authentication** – bcrypt‑hashed PIN, JWT tokens (24h expiry), account lockout after 5 failures
- **Role‑based access control** – user, verified_user, trader, admin with fine‑grained permissions
- **SQLite database** with SQLAlchemy (async) – stores users, wallets, trades, providers, rates
- **MCP server** – tools exposed to the AI agent with built‑in permission checks
- **Ollama integration** – uses `llama3.1:8b` (or any local model) via OpenAI‑compatible endpoint

## Architecture
Telegram User
│
▼
app.py (Command / Natural Language)
│
├─ auth_manager (JWT sessions)
├─ backend.py (balance, transfer, trade)
│ └─ router.py (market graph, BFS, discounts)
└─ agent.py (AI logic)
├─ OpenAI client → Ollama (local LLM)
└─ MCP client (stdio)
└─ mcp_server.py (tools with auth)
├─ backend functions
└─ market_router tools

## Requirements

- Python 3.10+
- [Ollama](https://ollama.com/) installed and running locally
- A Telegram bot token from [@BotFather](https://t.me/BotFather)

## Setup

### 1. Clone the repository

```bash
git clone <your-repo-url>
cd secure-money-bot
2. Create and activate a virtual environment
bash
python3 -m venv venv
source venv/bin/activate   # On Windows: venv\Scripts\activate
3. Install dependencies
The requirements.txt file is pinned to compatible versions:

bash
pip install -r requirements.txt
If you get a greenlet error, make sure greenlet>=3.0 is included (it’s already in the file).

4. Create your .env file
Copy the example and fill in your credentials:

bash
cp .env.example .env
nano .env
You must set:

TELEGRAM_BOT_TOKEN – your bot token from BotFather

JWT_SECRET_KEY – a random secret string (e.g., openssl rand -hex 32)

OLLAMA_MODEL – the model you pulled (default: llama3.1:8b)

5. Install and start Ollama
Install Ollama (see ollama.com) and pull the model:

bash
ollama pull llama3.1:8b
Then start the Ollama service (it may already run as a daemon):

bash
ollama serve
6. Initialize the database & seed demo data
The database is created automatically on first run. A demo user is seeded:

Telegram ID: 123456789

PIN: 1234

Balances: 50,000 USD and 25,000 USDT

To use the demo user, your Telegram account must have that exact Telegram ID (you can change it in database.py or just register a new user).

7. Run the bot
bash
python app.py
The bot will start polling and you can interact with it in Telegram.

Usage
Commands
Command	Description
/start	Welcome message
/register <username> <pin>	Create a new account
/login <pin>	Authenticate and receive a session token
/balance	Show your wallet balances
/transfer <from> <to> <amount>	Auto‑route transfer (best available route)
/trade <from> <to> <amount> <provider>	Transfer using a specific provider
/help	Show all commands
Natural Language (AI Agent)
After logging in, you can just type anything. Examples:

“show me all ways to convert 2000 USD to PHP”

“market overview”

“compare providers for EUR to USD”

“transfer 100 USDT to PHP”

The agent will use tools to fetch live market data and execute operations.

Customization
Changing the LLM behavior
Edit the system prompt in agent.py to change the assistant’s tone and instructions.

To use a different Ollama model (e.g., mistral:7b), update OLLAMA_MODEL in .env and pull the model.

Adding new providers / rates
Edit the seed data in database.py (the init_db function) or add them directly to the SQLite database. The market router will pick them up automatically.

Changing the maximum hops for conversions
Modify the max_hops parameter in the market_router.find_all_paths() call (default is 3).

Security
PINs are hashed with bcrypt.

JWT tokens expire after 24 hours.

Account lockout after 5 wrong PIN attempts (30 minutes).

All MCP tools require a valid JWT and enforce role‑based permissions.

The LLM runs offline – no data is sent to any cloud service.

The only external connection is to Telegram’s API (required for the bot to function).

Treat your .env file and moneybot.db as sensitive.

Troubleshooting
No module named 'greenlet'
Add greenlet>=3.0 to requirements.txt and reinstall.

TypeError: Application.run_polling() got an unexpected keyword argument 'start'
Make sure you’re using python-telegram-bot>=21.0 and the correct post_init/post_shutdown callbacks (see app.py). The final version of app.py in the repository uses the new API.

Dependency conflicts
Delete the virtual environment, ensure requirements.txt matches the pinned versions below, and reinstall.

Final working requirements.txt:

text
python-telegram-bot==21.4
pydantic==2.11.0
pydantic-settings==2.5.2
bcrypt==4.0.1
PyJWT==2.10.1
sqlalchemy>=2.0.35
aiosqlite==0.19.0
mcp==1.20.0
openai==1.13.3
loguru==0.7.2
httpx==0.27.2
greenlet>=3.0
MissingGreenlet error when accessing balances
Ensure backend.py uses selectinload(UserDB.wallet_balances) when fetching users (this is already done in the latest version).

LLM not responding or slow
Make sure Ollama is running (ollama serve) and the model is pulled. The first response may be slow as the model loads.

Project Structure
text
.
├── .env.example           # Environment template
├── config.py              # Settings from .env
├── database.py            # Async SQLite models + seed data
├── auth.py                # Registration, login, JWT sessions, roles
├── jwt_handler.py         # JWT creation & validation
├── router.py              # Market graph, BFS, smart routing
├── backend.py             # Business logic (balance, transfer)
├── mcp_server.py          # MCP server with tools + permissions
├── agent.py               # LLM agent (Ollama) with market intelligence
├── app.py                 # Telegram bot
├── requirements.txt       # Python dependencies
├── setup.sh               # Create venv & install
├── run.sh                 # Activate venv & run bot
└── README.md              # This file
License
MIT – use it, modify it, share it. No warranty.

Enjoy your private, AI‑powered currency assistant! 🚀

text

You can save this as `README.md` in your project folder. It covers all steps, including the dependency resolution journey you went through, so new users will have a smooth setup.