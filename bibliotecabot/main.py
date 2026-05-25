from __future__ import annotations

import logging

from telegram import BotCommand
from telegram.ext import Application

import bot as bot_module
from config import config
from scheduler import BookingScheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("bibliotecabot")


def build_application() -> Application:
    if not config.telegram_bot_token:
        raise SystemExit("TELEGRAM_BOT_TOKEN mancante.")

    app = Application.builder().token(config.telegram_bot_token).build()
    bot_module.register_handlers(app)

    async def notify(text: str) -> None:
        if config.telegram_chat_id:
            await app.bot.send_message(chat_id=config.telegram_chat_id, text=text)
        else:
            log.warning("notify without TELEGRAM_CHAT_ID: %s", text)

    scheduler = BookingScheduler(notify)
    app.bot_data["scheduler"] = scheduler

    async def post_init(_: Application) -> None:
        await app.bot.set_my_commands(
            [
                BotCommand("start", "Stato"),
                BotCommand("status", "Dettagli bot"),
                BotCommand("book", "Prenota subito oggi"),
                BotCommand("pause", "Pausa automatiche"),
                BotCommand("resume", "Riattiva automatiche"),
                BotCommand("help", "Comandi"),
            ]
        )
        scheduler.start()
        log.info("Scheduler avviato: %s", scheduler.next_booking_text())

    app.post_init = post_init
    return app


def main() -> None:
    app = build_application()
    log.info("Bot in avvio.")
    app.run_polling(allowed_updates=["message"])


if __name__ == "__main__":
    main()

