# BibliotecaBot

Python Telegram bot scaffold for booking a full-day study spot at Biblioteca BICF,
Universita degli Studi di Milano.

The known public EasyStaff API calls are implemented and tested. The authenticated
login POST and final booking POST/PUT are intentionally not guessed yet; see
`FINDINGS.md`.

## Layout

```text
bibliotecabot/
  main.py
  bot.py
  booker.py
  config.py
  scheduler.py
  requirements.txt
  deploy/
tests/
```

## Local setup

```bash
cd bibliotecabot
python3 -m venv venv
. venv/bin/activate
pip install -r requirements.txt
cp deploy/.env.example .env
```

Fill `.env`, then run:

```bash
python main.py
```

## Current limitation

`login()` and `book_slot()` raise `EndpointNotConfirmed` until the real POST
contracts are captured from DevTools or equivalent authenticated traffic.

