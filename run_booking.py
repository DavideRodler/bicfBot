from __future__ import annotations

import base64
import logging
import os
import sys
import time
from datetime import datetime, time as datetime_time
from zoneinfo import ZoneInfo

import requests

from booker import BookingError, TIMEZONE, book_slot, get_slots, login

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

CF = "RDLDVD02P22L378K"
COGNOME_NOME = "Davide Rodler"
EMAIL = "davide.rodler@gmail.com"


def wait_until_7am_rome() -> None:
    timezone = ZoneInfo(TIMEZONE)
    target_time = datetime_time(7, 0)

    while True:
        now = datetime.now(timezone)
        target = datetime.combine(now.date(), target_time, tzinfo=timezone)
        if now >= target:
            return

        seconds = min(30, max(1, int((target - now).total_seconds())))
        logger.info("In attesa delle 07:00 Europe/Rome, mancano %s secondi", seconds)
        time.sleep(seconds)


def main() -> int:
    username = _required_env("BIBLIO_USER")
    password = _required_env("BIBLIO_PASS")
    telegram_token = _required_env("TELEGRAM_BOT_TOKEN")
    telegram_chat_id = _required_env("TELEGRAM_CHAT_ID")

    if _env_bool("DRY_RUN"):
        return _run_dry_run(username, password, telegram_token, telegram_chat_id)

    wait_until_7am_rome()

    try:
        booking = book_slot(
            username=username,
            password=password,
            cf=CF,
            cognome_nome=COGNOME_NOME,
            email=EMAIL,
        )
    except BookingError as exc:
        logger.exception("Prenotazione fallita")
        _send_telegram_message(
            telegram_token,
            telegram_chat_id,
            f"Prenotazione BICF fallita: {exc}",
        )
        return 1

    code = _get_booking_code(booking)
    resource_name = _get_resource_name(booking)
    message = (
        "Prenotazione BICF confermata.\n"
        f"Codice: {code}\n"
        f"Posto: {resource_name}"
    )
    _send_telegram_message(telegram_token, telegram_chat_id, message)

    qr_code = booking.get("qr_code")
    if isinstance(qr_code, str) and qr_code:
        _send_telegram_photo(
            telegram_token,
            telegram_chat_id,
            _decode_qr_code(qr_code),
            caption=f"QR prenotazione {code}",
        )
    else:
        logger.warning("QR code non presente nella risposta di prenotazione")

    return 0


def _run_dry_run(
    username: str,
    password: str,
    telegram_token: str,
    telegram_chat_id: str,
) -> int:
    target_date = datetime.now(ZoneInfo(TIMEZONE)).date()
    try:
        session = login(username, password)
        slots = get_slots(session, target_date)
    except BookingError as exc:
        logger.exception("Dry run fallito")
        _send_telegram_message(
            telegram_token,
            telegram_chat_id,
            f"Test collegamenti BICF fallito: {exc}",
        )
        return 1

    _send_telegram_message(
        telegram_token,
        telegram_chat_id,
        "Test collegamenti BICF riuscito.\n"
        f"Login CAS: OK\n"
        f"Slot letti per {target_date.isoformat()}: {len(slots)}\n"
        "Prenotazione non eseguita.",
    )
    return 0


def _required_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"Variabile ambiente mancante: {name}")
    return value


def _env_bool(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _send_telegram_message(token: str, chat_id: str, text: str) -> None:
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat_id, "text": text},
        timeout=30,
    )
    response.raise_for_status()


def _send_telegram_photo(token: str, chat_id: str, image: bytes, caption: str) -> None:
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendPhoto",
        data={"chat_id": chat_id, "caption": caption},
        files={"photo": ("qr_code.png", image, "image/png")},
        timeout=30,
    )
    response.raise_for_status()


def _decode_qr_code(value: str) -> bytes:
    if "," in value and value.strip().lower().startswith("data:image"):
        value = value.split(",", 1)[1]
    return base64.b64decode(value)


def _get_booking_code(booking: dict) -> str:
    return str(
        booking.get("codice_prenotazione")
        or booking.get("reservation_code")
        or booking.get("code")
        or "n/d"
    )


def _get_resource_name(booking: dict) -> str:
    risorsa = booking.get("risorsa")
    if isinstance(risorsa, dict):
        return str(risorsa.get("resource_name") or risorsa.get("name") or "n/d")
    return "n/d"


if __name__ == "__main__":
    sys.exit(main())
