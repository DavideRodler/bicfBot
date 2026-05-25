from __future__ import annotations

from datetime import date

import responses

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bibliotecabot"))

import booker  # noqa: E402


def test_login_is_not_guessed() -> None:
    try:
        booker.login("user", "pass")
    except booker.EndpointNotConfirmed as exc:
        assert "Login POST" in str(exc)
    else:
        raise AssertionError("login should not be implemented before endpoint capture")


@responses.activate
def test_validate_session_true_on_200() -> None:
    session = booker.make_session()
    responses.get(f"{booker.API}/cliente/{booker.SEDE_ID}/primaria", status=200, json={})

    assert booker.validate_session(session) is True


@responses.activate
def test_validate_session_false_on_403() -> None:
    session = booker.make_session()
    responses.get(f"{booker.API}/cliente/{booker.SEDE_ID}/primaria", status=403)

    assert booker.validate_session(session) is False


@responses.activate
def test_fetch_slots_parses_confirmed_schedule_shape() -> None:
    target = date(2026, 5, 25)
    url = f"{booker.API}/entry/50/schedule/2026-05-25/25/39600"
    responses.get(
        url,
        status=200,
        json={
            "schedule": {
                "2026-05-25": {
                    "09:00-20:00": {
                        "disponibili": 12,
                        "su": 150,
                        "reserved": False,
                    }
                }
            }
        },
    )

    slots = booker.fetch_slots(booker.make_session(), target)

    assert len(slots) == 1
    assert slots[0].id == "09:00-20:00"
    assert slots[0].start_hhmm == "09:00"
    assert slots[0].end_hhmm == "20:00"
    assert slots[0].available == 12
    assert slots[0].capacity == 150


def test_find_target_slot() -> None:
    target = date(2026, 5, 25)
    slots = [
        booker.Slot("09:30-20:30", "09:30", "20:30", target),
        booker.Slot("09:00-20:00", "09:00", "20:00", target),
    ]

    assert booker.find_target_slot(slots).id == "09:00-20:00"


def test_book_slot_is_not_guessed() -> None:
    target = date(2026, 5, 25)
    slot = booker.Slot("09:00-20:00", "09:00", "20:00", target, available=1)

    try:
        booker.book_slot(booker.make_session(), slot, "CF", "Name", "a@example.com")
    except booker.EndpointNotConfirmed as exc:
        assert "Booking POST" in str(exc)
    else:
        raise AssertionError("book_slot should not be implemented before endpoint capture")

