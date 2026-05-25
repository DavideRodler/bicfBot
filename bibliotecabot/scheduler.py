from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from typing import Awaitable, Callable

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

import booker
from config import TIMEZONE, config

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore

log = logging.getLogger("bibliotecabot.scheduler")
Notify = Callable[[str], Awaitable[None]]

GIORNI = ["lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica"]


def today_rome() -> date:
    if ZoneInfo:
        return datetime.now(ZoneInfo(TIMEZONE)).date()
    return datetime.now().date()


def format_day(day: date) -> str:
    return f"{GIORNI[day.weekday()]} {day.isoformat()}"


class BookingScheduler:
    def __init__(self, notify: Notify) -> None:
        self.notify = notify
        self.scheduler = AsyncIOScheduler(timezone=TIMEZONE)
        self._cached_slot: booker.Slot | None = None
        self._cached_for: date | None = None

    def start(self) -> None:
        self.scheduler.add_job(
            self.phase1_prefetch,
            CronTrigger(hour=6, minute=59, second=45),
            id="phase1_prefetch",
            replace_existing=True,
        )
        self.scheduler.add_job(
            self.phase2_book,
            CronTrigger(hour=7, minute=0, second=0),
            id="phase2_book",
            replace_existing=True,
        )
        self.scheduler.start()

    def next_booking_text(self) -> str:
        if not config.booking_active:
            return "in pausa"
        return f"{format_day(today_rome())} alle 07:00"

    @staticmethod
    def _skip_reason(day: date) -> str | None:
        if not config.booking_active:
            return "bot in pausa"
        if day.weekday() >= 5:
            return "weekend"
        return None

    async def phase1_prefetch(self) -> None:
        day = today_rome()
        self._cached_slot = None
        self._cached_for = day

        skip = self._skip_reason(day)
        if skip:
            log.info("prefetch skip: %s", skip)
            return

        try:
            session = await asyncio.to_thread(
                booker.login, config.biblio_username, config.biblio_password
            )
            slots = await asyncio.to_thread(booker.fetch_slots, session, day)
            self._cached_slot = booker.find_target_slot(slots)
        except booker.EndpointNotConfirmed as exc:
            await self.notify(f"Configurazione incompleta: {exc}")
        except booker.BookingError as exc:
            log.exception("prefetch failed")
            await self.notify(f"Errore prefetch BibliotecaBot: {exc}")

    async def phase2_book(self) -> None:
        day = today_rome()
        skip = self._skip_reason(day)
        if skip:
            log.info("booking skip: %s", skip)
            return

        try:
            session = await asyncio.to_thread(
                booker.login, config.biblio_username, config.biblio_password
            )
            slot = self._cached_slot if self._cached_for == day else None
            if slot is None:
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
            await self.notify(msg)
        except (booker.EndpointNotConfirmed, booker.SlotNotFound, booker.SlotFull) as exc:
            msg = f"Prenotazione BibliotecaBot non completata: {exc}"
            config.last_booking_result = msg
            await self.notify(msg)
        except booker.BookingError as exc:
            log.exception("booking failed")
            msg = f"Errore prenotazione BibliotecaBot: {exc}"
            config.last_booking_result = msg
            await self.notify(msg)
        finally:
            self._cached_slot = None
            self._cached_for = None
