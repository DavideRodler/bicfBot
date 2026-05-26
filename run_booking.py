from __future__ import annotations

import base64
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, time as datetime_time
from zoneinfo import ZoneInfo

import requests

from booker import BookingError, TIMEZONE, book_slot, get_form_fields, get_slots, make_session

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

CF = "RDLDVD02P22L378K"
COGNOME_NOME = "Davide Rodler"
EMAIL = "davide.rodler@gmail.com"


@dataclass(frozen=True)
class Account:
    label: str
    cf: str
    cognome_nome: str
    email: str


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
    telegram_token = _required_env("TELEGRAM_BOT_TOKEN")
    telegram_chat_id = _required_env("TELEGRAM_CHAT_ID")
    accounts = _load_accounts()

    if _env_bool("DRY_RUN"):
        return _run_dry_run(accounts, telegram_token, telegram_chat_id)

    wait_until_7am_rome()
    return _run_bookings(accounts, telegram_token, telegram_chat_id)


def _run_bookings(
    accounts: list[Account],
    telegram_token: str,
    telegram_chat_id: str,
) -> int:
    failed = False

    with ThreadPoolExecutor(max_workers=len(accounts)) as executor:
        futures = {
            executor.submit(
                book_slot,
                cf=account.cf,
                cognome_nome=account.cognome_nome,
                email=account.email,
            ): account
            for account in accounts
        }

        for future in as_completed(futures):
            account = futures[future]
            try:
                booking = future.result()
            except BookingError as exc:
                logger.exception("Prenotazione fallita per %s", account.label)
                _send_telegram_message(
                    telegram_token,
                    telegram_chat_id,
                    f"Prenotazione BICF fallita per {account.label}: {exc}",
                )
                failed = True
                continue

            _send_booking_success(telegram_token, telegram_chat_id, account, booking)

    return 1 if failed else 0


def _run_dry_run(
    accounts: list[Account],
    telegram_token: str,
    telegram_chat_id: str,
) -> int:
    target_date = datetime.now(ZoneInfo(TIMEZONE)).date()
    failed = False

    with ThreadPoolExecutor(max_workers=len(accounts)) as executor:
        futures = {
            executor.submit(_dry_run_account, account, target_date): account
            for account in accounts
        }

        for future in as_completed(futures):
            account = futures[future]
            try:
                slot_count, field_codes = future.result()
            except BookingError as exc:
                logger.exception("Dry run fallito per %s", account.label)
                _send_telegram_message(
                    telegram_token,
                    telegram_chat_id,
                    f"Test collegamenti BICF fallito per {account.label}: {exc}",
                )
                failed = True
                continue

            _send_telegram_message(
                telegram_token,
                telegram_chat_id,
                f"Test collegamenti BICF riuscito per {account.label}.\n"
                "Form pubblico: OK\n"
                f"Campi: {', '.join(field_codes)}\n"
                f"Slot letti per {target_date.isoformat()}: {slot_count}\n"
                "Prenotazione non eseguita.",
            )

    return 1 if failed else 0


def _load_accounts() -> list[Account]:
    accounts = [
        Account(
            label=COGNOME_NOME,
            cf=CF,
            cognome_nome=COGNOME_NOME,
            email=EMAIL,
        )
    ]

    second_account = _optional_account("BIBLIO2")
    if second_account:
        accounts.append(second_account)
    return accounts


def _optional_account(prefix: str) -> Account | None:
    fields = {
        "cf": f"{prefix}_CF",
        "cognome_nome": f"{prefix}_NAME",
        "email": f"{prefix}_EMAIL",
    }
    values = {field: _env(env_name) for field, env_name in fields.items()}

    if not any(values.values()):
        return None

    missing = [fields[name] for name, value in values.items() if not value]
    if missing:
        missing_env = ", ".join(missing)
        raise SystemExit(f"Secrets secondo account incompleti: {missing_env}")

    return Account(label=values["cognome_nome"], **values)


def _dry_run_account(account: Account, target_date) -> tuple[int, list[str]]:
    session = make_session()
    fields = get_form_fields(session)
    field_codes = [str(field.get("codice")) for field in fields if field.get("codice")]
    required = {"codice_fiscale", "cognome_nome", "email"}
    missing = sorted(required - set(field_codes))
    if missing:
        raise BookingError(f"Campi pubblici mancanti: {', '.join(missing)}")
    return len(get_slots(session, target_date)), field_codes


def _send_booking_success(
    token: str,
    chat_id: str,
    account: Account,
    booking: dict,
) -> None:
    code = _get_booking_code(booking)
    resource_name = _get_resource_name(booking)
    message = (
        f"Prenotazione BICF confermata per {account.label}.\n"
        f"Codice: {code}\n"
        f"Posto: {resource_name}"
    )
    _send_telegram_message(token, chat_id, message)

    qr_code = booking.get("qr_code")
    if isinstance(qr_code, str) and qr_code:
        _send_telegram_photo(
            token,
            chat_id,
            _decode_qr_code(qr_code),
            caption=f"QR prenotazione {account.label} {code}",
        )
    else:
        logger.warning("QR code non presente per %s", account.label)


def _required_env(name: str) -> str:
    value = _env(name)
    if not value:
        raise SystemExit(f"Variabile ambiente mancante: {name}")
    return value


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _env_bool(name: str) -> bool:
    return _env(name).lower() in {"1", "true", "yes", "on"}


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
