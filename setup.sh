#!/bin/bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
echo "Environment ready. Copy .env.example to .env and fill in TELEGRAM_BOT_TOKEN."