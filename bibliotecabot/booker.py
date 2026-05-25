from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import requests

BASE_URL = "https://prenotabiblio.sba.unimi.it"
API = f"{BASE_URL}/portalePlanningAPI/api"

SERVICE_ID = 50
SEDE_ID = 2
DURATION_PARAM = 25
DURATION_SECS = 39600
TARGET_SLOT_START = "09:00"
TARGET_SLOT_END = "20:00"
TIPO_UTENTE = "Esterno Registrato"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
    "Origin": BASE_URL,
    "Referer": f"{BASE_URL}/portalePlanning/biblio",
}

log = logging.getLogger("bibliotecabot.booker")


@dataclass
class Slot:
    id: str
    start_hhmm: str
    end_hhmm: str
    date: date
    available: int | None = None
    capacity: int | None = None
    reserved: bool = False
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def is_available(self) -> bool:
        return self.available is None or self.available > 0


class EndpointNotConfirmed(Exception):
    pass


class SessionExpired(Exception):
    pass


class SlotNotFound(Exception):
    pass


class SlotFull(Exception):
    pass


class BookingError(Exception):
    pass


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    return session


def login(
    username: str,
    password: str,
    tipo_utente: str = TIPO_UTENTE,
) -> requests.Session:
    raise EndpointNotConfirmed(
        "Login POST is not confirmed yet. Capture it from DevTools and update FINDINGS.md."
    )


def validate_session(session: requests.Session, timeout: float = 10.0) -> bool:
    try:
        resp = session.get(f"{API}/cliente/{SEDE_ID}/primaria", timeout=timeout)
    except requests.RequestException:
        return False
    return resp.status_code == 200


def fetch_slots(
    session: requests.Session,
    target_date: date,
    timeout: float = 10.0,
) -> list[Slot]:
    url = (
        f"{API}/entry/{SERVICE_ID}/schedule/"
        f"{target_date.isoformat()}/{DURATION_PARAM}/{DURATION_SECS}"
    )
    try:
        resp = session.get(url, timeout=timeout)
    except requests.RequestException as exc:
        raise BookingError(f"Errore di rete nel recupero slot: {exc}") from exc

    if resp.status_code in {401, 403}:
        raise SessionExpired("Sessione non valida o scaduta.")
    if resp.status_code != 200:
        raise BookingError(f"HTTP {resp.status_code} nel recupero slot.")

    try:
        payload = resp.json()
    except ValueError as exc:
        raise BookingError("Risposta schedule non JSON.") from exc

    return parse_slots(payload, target_date)


def parse_slots(payload: Any, target_date: date) -> list[Slot]:
    if isinstance(payload, dict) and isinstance(payload.get("schedule"), dict):
        return _parse_schedule_dict(payload["schedule"], target_date)
    if isinstance(payload, list):
        return _parse_slot_list(payload, target_date)
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return _parse_slot_list(payload["data"], target_date)
    return []


def _parse_schedule_dict(schedule: dict[str, Any], target_date: date) -> list[Slot]:
    day_data = schedule.get(target_date.isoformat())
    if not isinstance(day_data, dict):
        return []

    slots: list[Slot] = []
    for time_range, data in day_data.items():
        if not isinstance(time_range, str) or "-" not in time_range:
            continue
        start, end = [part.strip() for part in time_range.split("-", 1)]
        raw = data if isinstance(data, dict) else {}
        slots.append(
            Slot(
                id=time_range,
                start_hhmm=start,
                end_hhmm=end,
                date=target_date,
                available=_int_or_none(raw.get("disponibili")),
                capacity=_int_or_none(raw.get("su")),
                reserved=bool(raw.get("reserved", False)),
                raw=raw,
            )
        )
    return slots


def _parse_slot_list(items: list[Any], target_date: date) -> list[Slot]:
    slots: list[Slot] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        start = str(item.get("start") or item.get("start_hhmm") or "")
        end = str(item.get("end") or item.get("end_hhmm") or "")
        slot_id = str(item.get("id") or item.get("slotId") or f"{start}-{end}")
        if not start or not end:
            continue
        slots.append(
            Slot(
                id=slot_id,
                start_hhmm=start[:5],
                end_hhmm=end[:5],
                date=target_date,
                available=_int_or_none(item.get("disponibili") or item.get("available")),
                capacity=_int_or_none(item.get("su") or item.get("capacity")),
                reserved=bool(item.get("reserved", False)),
                raw=item,
            )
        )
    return slots


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def find_target_slot(slots: list[Slot]) -> Slot | None:
    for slot in slots:
        if slot.start_hhmm == TARGET_SLOT_START and slot.end_hhmm == TARGET_SLOT_END:
            return slot
    return None


def book_slot(
    session: requests.Session,
    slot: Slot,
    codice_fiscale: str,
    cognome_nome: str,
    email: str,
) -> bool:
    if not slot.is_available:
        raise SlotFull("Lo slot esiste ma non ha posti disponibili.")
    raise EndpointNotConfirmed(
        "Booking POST/PUT is not confirmed yet. Capture it from DevTools and update FINDINGS.md."
    )


def book_with_retries(
    username: str,
    password: str,
    target_date: date,
    codice_fiscale: str,
    cognome_nome: str,
    email: str,
    attempts: int = 3,
) -> bool:
    last_error: Exception | None = None
    for _ in range(attempts):
        try:
            session = login(username, password)
            slots = fetch_slots(session, target_date)
            slot = find_target_slot(slots)
            if slot is None:
                raise SlotNotFound("Slot 09:00-20:00 non trovato.")
            return book_slot(session, slot, codice_fiscale, cognome_nome, email)
        except SessionExpired as exc:
            last_error = exc
            continue
    if last_error:
        raise last_error
    return False

