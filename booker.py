from __future__ import annotations

import logging
import time
from datetime import date, datetime, time as datetime_time, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import requests
from lxml import html

logger = logging.getLogger(__name__)

BASE_URL = "https://prenotabiblio.sba.unimi.it"
API_BASE = f"{BASE_URL}/portalePlanningAPI/api"
AUTH_URL = f"{BASE_URL}/auth/auth_planning.php"
CAS_LOGIN_URL = "https://cas.unimi.it/login"

ENTRY_TYPE = 50
AREA = 25
CLIENTE_ID = 2
TIMEZONE = "Europe/Rome"
DURATA = 39600

DEFAULT_TIMEOUT = 30

API_HEADERS = {
    "x-cliente": str(CLIENTE_ID),
    "x-app-locale": "it",
    "Accept": "application/json, text/plain, */*",
    "Origin": BASE_URL,
}

SESSION_HEADERS = {
    **API_HEADERS,
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
}


class BookingError(Exception):
    """Raised when the booking flow cannot complete."""


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(SESSION_HEADERS)
    return session


def login(username: str, password: str) -> requests.Session:
    if not username or not password:
        raise BookingError("Credenziali BICF mancanti.")

    session = make_session()

    try:
        response = session.get(AUTH_URL, allow_redirects=True, timeout=DEFAULT_TIMEOUT)
        _raise_for_status(response, "apertura login CAS")
    except requests.RequestException as exc:
        raise BookingError(f"Errore di rete durante il login CAS: {exc}") from exc

    fields = _extract_form_fields(response.text)
    lt = fields.get("lt")
    execution = fields.get("execution")
    service = fields.get("service") or _query_param(response.url, "service")

    if not lt or not execution or not service:
        raise BookingError("Login CAS: campi hidden lt/execution/service non trovati.")

    form = {
        "username": username,
        "password": password,
        "selTipoUtente": "E",
        "lt": lt,
        "execution": execution,
        "service": service,
        "_eventId": "submit",
        "_responsive": "responsive",
        "hCancelLoginLink": "http://www.unimi.it",
        "hForgotPasswordLink": "https://auth.unimi.it/password/",
    }

    try:
        response = session.post(
            CAS_LOGIN_URL,
            data=form,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Referer": response.url,
            },
            allow_redirects=True,
            timeout=DEFAULT_TIMEOUT,
        )
        _raise_for_status(response, "invio credenziali CAS")
    except requests.RequestException as exc:
        raise BookingError(f"Errore di rete durante l'invio credenziali CAS: {exc}") from exc

    if "cas.unimi.it/login" in response.url and _extract_form_fields(response.text).get("lt"):
        raise BookingError("Login CAS non riuscito: credenziali rifiutate o form ripresentato.")

    logger.info("Login completato, URL finale: %s", response.url)
    return session


def get_slots(session: requests.Session, target_date: date) -> list[dict]:
    target = _coerce_date(target_date)
    url = f"{API_BASE}/entry/{ENTRY_TYPE}/schedule/{target.isoformat()}/{AREA}/{DURATA}"

    try:
        response = session.get(
            url,
            headers=API_HEADERS,
            allow_redirects=True,
            timeout=DEFAULT_TIMEOUT,
        )
        _raise_for_status(response, "recupero slot")
        payload = response.json()
    except ValueError as exc:
        raise BookingError("Risposta slot non JSON.") from exc
    except requests.RequestException as exc:
        raise BookingError(f"Errore di rete nel recupero slot: {exc}") from exc

    return _extract_slots(payload, target)


def get_form_fields(session: requests.Session) -> list[dict]:
    try:
        response = session.get(
            f"{API_BASE}/cliente/biblio/formData/{ENTRY_TYPE}",
            headers=API_HEADERS,
            allow_redirects=True,
            timeout=DEFAULT_TIMEOUT,
        )
        _raise_for_status(response, "recupero campi form")
        payload = response.json()
    except ValueError as exc:
        raise BookingError("Risposta formData non JSON.") from exc
    except requests.RequestException as exc:
        raise BookingError(f"Errore di rete nel recupero campi form: {exc}") from exc

    if payload == "login":
        raise BookingError("Il servizio richiede login per il form pubblico.")
    if not isinstance(payload, list):
        raise BookingError("Risposta formData in formato inatteso.")
    return [field for field in payload if isinstance(field, dict)]


def store_booking(
    session: requests.Session,
    start_time: int,
    end_time: int,
    cf: str,
    cognome_nome: str,
    email: str,
    recaptcha_token: str = "",
) -> dict:
    payload = {
        "reservation_number": 0,
        "cliente": "biblio",
        "start_time": int(start_time),
        "end_time": int(end_time),
        "durata": DURATA,
        "entry_type": ENTRY_TYPE,
        "area": AREA,
        "public_primary": cf,
        "utente": {
            "codice_fiscale": cf,
            "cognome_nome": cognome_nome,
            "email": email,
        },
        "servizio": {},
        "backoffice": {},
        "risorsa": None,
        "recaptchaToken": recaptcha_token,
        "timezone": TIMEZONE,
    }

    try:
        response = session.post(
            f"{API_BASE}/entry/store",
            json=payload,
            headers=API_HEADERS,
            allow_redirects=True,
            timeout=DEFAULT_TIMEOUT,
        )
        _raise_for_status(response, "creazione prenotazione")
        result = response.json()
    except ValueError as exc:
        raise BookingError("Risposta store non JSON.") from exc
    except requests.RequestException as exc:
        raise BookingError(f"Errore di rete nella creazione prenotazione: {exc}") from exc

    if not isinstance(result, dict):
        raise BookingError("Risposta store in formato inatteso.")
    return result


def confirm_booking(session: requests.Session, entry_id: int | str) -> dict:
    try:
        response = session.post(
            f"{API_BASE}/entry/confirm/{entry_id}",
            headers=API_HEADERS,
            allow_redirects=True,
            timeout=DEFAULT_TIMEOUT,
        )
        _raise_for_status(response, "conferma prenotazione")
        result = response.json()
    except ValueError as exc:
        raise BookingError("Risposta confirm non JSON.") from exc
    except requests.RequestException as exc:
        raise BookingError(f"Errore di rete nella conferma prenotazione: {exc}") from exc

    if not isinstance(result, dict):
        raise BookingError("Risposta confirm in formato inatteso.")
    return result


def book_slot(
    cf: str,
    cognome_nome: str,
    email: str,
    username: str = "",
    password: str = "",
    target_date: date | str | None = None,
    recaptcha_token: str = "",
    retry_seconds: int = 20,
    max_retries: int = 30,
    require_login: bool = False,
    confirm_after_store: bool = False,
) -> dict:
    target = (
        _coerce_date(target_date)
        if target_date is not None
        else datetime.now(ZoneInfo(TIMEZONE)).date()
    )
    last_error: Exception | None = None

    for attempt in range(1, max_retries + 1):
        try:
            logger.info("Tentativo prenotazione %s/%s per %s", attempt, max_retries, target)
            session = login(username, password) if require_login else make_session()
            slots = get_slots(session, target)
            slot = _pick_first_available(slots)
            if slot is None:
                raise BookingError(f"Nessuno slot disponibile per {target.isoformat()}.")

            start_time = _slot_time(slot, "start_time")
            end_time = _slot_time(slot, "end_time")
            if start_time is None or end_time is None:
                raise BookingError("Slot disponibile senza start_time/end_time validi.")

            stored = store_booking(
                session,
                start_time,
                end_time,
                cf,
                cognome_nome,
                email,
                recaptcha_token=recaptcha_token,
            )
            entry_id = _extract_entry_id(stored)
            if entry_id is None:
                raise BookingError("Risposta store senza entry id.")

            confirmed = None
            if confirm_after_store:
                confirmed = confirm_booking(session, entry_id)
                if confirmed.get("status") != "updated":
                    raise BookingError(f"Conferma inattesa: {confirmed}")

            return {
                **stored,
                "entry_id": entry_id,
                "confirm": confirmed,
                "selected_slot": slot,
            }
        except BookingError as exc:
            last_error = exc
            logger.warning("Tentativo %s/%s fallito: %s", attempt, max_retries, exc)
            if attempt < max_retries:
                time.sleep(retry_seconds)

    raise BookingError(
        f"Prenotazione non completata dopo {max_retries} tentativi: {last_error}"
    )


def _extract_form_fields(markup: str) -> dict[str, str]:
    try:
        document = html.fromstring(markup)
    except (TypeError, ValueError):
        return {}

    fields: dict[str, str] = {}
    for element in document.xpath("//input[@name]"):
        name = element.get("name")
        value = element.get("value", "")
        if name:
            fields[name] = value
    return fields


def _query_param(url: str, name: str) -> str:
    values = parse_qs(urlparse(url).query).get(name)
    return values[0] if values else ""


def _extract_slots(payload: Any, target_date: date) -> list[dict]:
    if isinstance(payload, list):
        return [_normalize_slot(slot, target_date) for slot in payload if isinstance(slot, dict)]

    if not isinstance(payload, dict):
        return []

    for key in ("data", "slots", "items"):
        value = payload.get(key)
        if isinstance(value, list):
            return [_normalize_slot(slot, target_date) for slot in value if isinstance(slot, dict)]

    schedule = payload.get("schedule")
    if isinstance(schedule, list):
        return [_normalize_slot(slot, target_date) for slot in schedule if isinstance(slot, dict)]
    if isinstance(schedule, dict):
        return _flatten_schedule(schedule, target_date)

    return []


def _flatten_schedule(schedule: dict, target_date: date) -> list[dict]:
    day_schedule = schedule.get(target_date.isoformat(), schedule)
    if not isinstance(day_schedule, dict):
        return []

    slots: list[dict] = []
    for key, value in day_schedule.items():
        if not isinstance(value, dict):
            continue
        slot = _normalize_slot(value, target_date)
        if "start_time" not in slot or "end_time" not in slot:
            start_time, end_time = _parse_time_range(key, target_date)
            if start_time is not None and end_time is not None:
                slot.setdefault("start_time", start_time)
                slot.setdefault("end_time", end_time)
        slots.append(slot)
    return slots


def _normalize_slot(slot: dict, target_date: date) -> dict:
    normalized = dict(slot)
    if _slot_time(normalized, "start_time") is not None and _slot_time(normalized, "end_time") is not None:
        return normalized

    start_value = normalized.get("start") or normalized.get("start_hhmm") or normalized.get("startTime")
    end_value = normalized.get("end") or normalized.get("end_hhmm") or normalized.get("endTime")
    start_time, end_time = _parse_slot_times(start_value, end_value, target_date)
    if start_time is not None and end_time is not None:
        normalized.setdefault("start_time", start_time)
        normalized.setdefault("end_time", end_time)
    return normalized


def _parse_slot_times(start_value: Any, end_value: Any, target_date: date) -> tuple[int | None, int | None]:
    start_time = _parse_single_time(start_value, target_date)
    end_time = _parse_single_time(end_value, target_date)
    if start_time is not None and end_time is not None:
        if end_time <= start_time:
            end_time += 24 * 60 * 60
        return start_time, end_time
    if isinstance(start_value, str) and isinstance(end_value, str):
        return _parse_time_range(f"{start_value}-{end_value}", target_date)
    return None, None


def _parse_single_time(value: Any, target_date: date) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        pass

    if not isinstance(value, str):
        return None

    text = value.strip()
    if "T" in text:
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo(TIMEZONE))
        return int(parsed.timestamp())

    if ":" in text:
        try:
            hour, minute = [int(part) for part in text[:5].split(":", 1)]
        except ValueError:
            return None
        parsed = datetime.combine(
            target_date,
            datetime_time(hour, minute),
            tzinfo=ZoneInfo(TIMEZONE),
        )
        return int(parsed.timestamp())

    return None


def _parse_time_range(value: str, target_date: date) -> tuple[int | None, int | None]:
    if not isinstance(value, str) or "-" not in value:
        return None, None

    start_text, end_text = [part.strip() for part in value.split("-", 1)]
    try:
        start_hour, start_minute = [int(part) for part in start_text[:5].split(":", 1)]
        end_hour, end_minute = [int(part) for part in end_text[:5].split(":", 1)]
    except ValueError:
        return None, None

    tz = ZoneInfo(TIMEZONE)
    start = datetime.combine(
        target_date,
        datetime_time(start_hour, start_minute),
        tzinfo=tz,
    )
    end = datetime.combine(
        target_date,
        datetime_time(end_hour, end_minute),
        tzinfo=tz,
    )
    if end <= start:
        end += timedelta(days=1)
    return int(start.timestamp()), int(end.timestamp())


def _pick_first_available(slots: list[dict]) -> dict | None:
    available = [
        slot
        for slot in slots
        if _is_available(slot)
        and _slot_time(slot, "start_time") is not None
        and _slot_time(slot, "end_time") is not None
    ]
    if not available:
        return None
    return sorted(available, key=lambda slot: _slot_time(slot, "start_time") or 0)[0]


def _is_available(slot: dict) -> bool:
    for key in (
        "available",
        "disponibili",
        "posti_disponibili",
        "availability",
        "free",
        "liberi",
    ):
        if key in slot:
            return _positive(slot[key])

    for key in ("full", "reserved", "disabled", "unavailable", "occupied"):
        if _truthy(slot.get(key)):
            return False

    return True


def _positive(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    try:
        return int(value) > 0
    except (TypeError, ValueError):
        return bool(value)


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "si"}
    return bool(value)


def _slot_time(slot: dict, key: str) -> int | None:
    value = slot.get(key)
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _extract_entry_id(payload: dict) -> int | str | None:
    entry = payload.get("entry")
    if isinstance(entry, dict):
        return entry.get("id") or entry.get("entry_id")
    if entry is not None:
        return entry
    return payload.get("entry_id") or payload.get("id")


def _coerce_date(value: date | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise TypeError(f"Data non valida: {value!r}")


def _raise_for_status(response: requests.Response, context: str) -> None:
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        detail = response.text.strip().replace("\n", " ")[:500]
        raise BookingError(
            f"{context}: HTTP {response.status_code} {response.reason}. {detail}"
        ) from exc
