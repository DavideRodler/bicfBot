from __future__ import annotations

import asyncio

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

import booker
from config import config
from scheduler import BookingScheduler, format_day, today_rome


def _authorized(update: Update) -> bool:
    if not config.telegram_chat_id:
        return True
    return str(update.effective_chat.id) == str(config.telegram_chat_id)


def _scheduler(context: ContextTypes.DEFAULT_TYPE) -> BookingScheduler:
    return context.application.bot_data["scheduler"]


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _authorized(update):
        return
    sched = _scheduler(context)
    await update.message.reply_text(
        "BibliotecaBot\n"
        f"Stato: {'attivo' if config.booking_active else 'in pausa'}\n"
        f"Prossima prenotazione: {sched.next_booking_text()}\n"
        f"Ultima prenotazione: {config.last_booking_result}"
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _authorized(update):
        return
    await update.message.reply_text(
        "/start - stato\n"
        "/status - dettagli\n"
        "/book - prova prenotazione immediata per oggi\n"
        "/pause - pausa automatiche\n"
        "/resume - riattiva automatiche\n"
        "/help - comandi"
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _authorized(update):
        return
    await update.message.reply_text(
        f"Stato: {'attivo' if config.booking_active else 'in pausa'}\n"
        f"Target: Biblioteca BICF 1 piano last minute, 09:00-20:00\n"
        f"Prossima prenotazione: {_scheduler(context).next_booking_text()}\n"
        f"Ultima prenotazione: {config.last_booking_result}"
    )


async def cmd_pause(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _authorized(update):
        return
    config.set_active(False)
    await update.message.reply_text("Prenotazioni automatiche in pausa.")


async def cmd_resume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _authorized(update):
        return
    config.set_active(True)
    await update.message.reply_text(
        f"Prenotazioni automatiche attive. Prossima: {_scheduler(context).next_booking_text()}."
    )


async def cmd_book(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _authorized(update):
        return
    day = today_rome()
    await update.message.reply_text(f"Tento prenotazione per {format_day(day)}...")
    try:
        session = await asyncio.to_thread(
            booker.login, config.biblio_username, config.biblio_password
        )
        slots = await asyncio.to_thread(booker.fetch_slots, session, day)
        slot = booker.find_target_slot(slots)
        if slot is None:
            raise booker.SlotNotFound("Slot 09:00-20:00 non trovato.")
        await asyncio.to_thread(
            booker.book_slot,
            session,
            slot,
            config.biblio_codice_fiscale,
            config.biblio_cognome_nome,
            config.biblio_email,
        )
        msg = f"Prenotato Biblioteca BICF per {format_day(day)} 09:00-20:00."
        config.last_booking_result = msg
        await update.message.reply_text(msg)
    except (booker.EndpointNotConfirmed, booker.SlotNotFound, booker.SlotFull) as exc:
        await update.message.reply_text(f"Non completato: {exc}")
    except booker.BookingError as exc:
        await update.message.reply_text(f"Errore: {exc}")


def register_handlers(app: Application) -> None:
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("book", cmd_book))
    app.add_handler(CommandHandler("pause", cmd_pause))
    app.add_handler(CommandHandler("resume", cmd_resume))
    app.add_handler(CommandHandler("help", cmd_help))

