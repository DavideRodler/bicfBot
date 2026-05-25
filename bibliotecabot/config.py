from __future__ import annotations

import json
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
ENV_PATH = BASE_DIR / ".env"

if load_dotenv:
    load_dotenv(ENV_PATH)

TIMEZONE = "Europe/Rome"


def _parse_bool(value: object, default: bool = True) -> bool:
    if value is None or value == "":
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _load_json_file() -> dict:
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


class Config:
    def __init__(self) -> None:
        fileconf = _load_json_file()

        self.telegram_bot_token = (
            os.environ.get("TELEGRAM_BOT_TOKEN")
            or fileconf.get("telegram_bot_token", "")
        )
        self.telegram_chat_id = (
            os.environ.get("TELEGRAM_CHAT_ID")
            or fileconf.get("telegram_chat_id", "")
        )
        self.biblio_username = (
            os.environ.get("BIBLIO_USERNAME")
            or fileconf.get("biblio_username", "")
        )
        self.biblio_password = (
            os.environ.get("BIBLIO_PASSWORD")
            or fileconf.get("biblio_password", "")
        )
        self.biblio_codice_fiscale = (
            os.environ.get("BIBLIO_CODICE_FISCALE")
            or fileconf.get("biblio_codice_fiscale", "")
        )
        self.biblio_email = (
            os.environ.get("BIBLIO_EMAIL")
            or fileconf.get("biblio_email", "")
        )
        self.biblio_cognome_nome = (
            os.environ.get("BIBLIO_COGNOME_NOME")
            or fileconf.get("biblio_cognome_nome", "")
        )
        self.booking_active = _parse_bool(
            os.environ.get("BOOKING_ACTIVE", fileconf.get("booking_active")), True
        )

        self.last_booking_result = "Nessuna prenotazione ancora."

    def set_active(self, active: bool) -> None:
        self.booking_active = active
        data = _load_json_file()
        data["booking_active"] = active
        try:
            CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass


config = Config()

