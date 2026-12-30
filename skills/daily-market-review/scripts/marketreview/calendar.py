"""Minimal trading calendar for the daily market review skill.

A-share closed dates live in ``assets/trading_calendar.json``.  Shanghai,
Shenzhen and Beijing share that calendar.  Hong Kong closed dates and
half-day sessions live in ``assets/hk_trading_calendar.json``.  Half-day
dates remain trading days.

Yearly maintenance is additive: drop in the next year's dates and rerun
the unit tests.  A missing year is an error, never a silent closed day.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CALENDAR_PATH = SKILL_ROOT / "assets" / "trading_calendar.json"
DEFAULT_HK_CALENDAR_PATH = SKILL_ROOT / "assets" / "hk_trading_calendar.json"
_WALK_LIMIT_DAYS = 800
_HK_MARKET = "hk"


class CalendarUnavailableError(ValueError):
    """Raised when calendar data for a year is missing."""


class TradingCalendar:
    def __init__(
        self,
        calendar_path: Path | str | None = None,
        hk_calendar_path: Path | str | None = None,
    ) -> None:
        self._closed_by_market_year: dict[str, dict[int, frozenset[date]]] = {
            "a_share": _load_closed_dates(
                Path(calendar_path) if calendar_path else DEFAULT_CALENDAR_PATH
            ),
            _HK_MARKET: _load_closed_dates(
                Path(hk_calendar_path) if hk_calendar_path else DEFAULT_HK_CALENDAR_PATH
            ),
        }

    def is_trading_day(self, trade_date: date | str, market: str = "sh") -> bool:
        value = _as_date(trade_date)
        closed = self._load_year(value.year, market)
        if value.weekday() >= 5:
            return False
        return value not in closed

    def previous_trading_day(self, trade_date: date | str, market: str = "sh") -> date | None:
        cursor = _as_date(trade_date) - timedelta(days=1)
        for _ in range(_WALK_LIMIT_DAYS):
            closed = self._load_year(cursor.year, market)
            if cursor.weekday() < 5 and cursor not in closed:
                return cursor
            cursor -= timedelta(days=1)
        return None

    def _load_year(self, year: int, market: str) -> frozenset[date]:
        closed_by_year = self._closed_by_market_year[_calendar_key(market)]
        if year not in closed_by_year:
            raise CalendarUnavailableError(f"calendar year unavailable: {year}")
        return closed_by_year[year]


def _calendar_key(market: str) -> str:
    if market.strip().lower() == _HK_MARKET:
        return _HK_MARKET
    return "a_share"


def _load_closed_dates(path: Path) -> dict[int, frozenset[date]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    closed_by_year: dict[int, frozenset[date]] = {}
    for year_text, year_payload in payload.items():
        year = int(year_text)
        closed = frozenset(date.fromisoformat(item) for item in year_payload["closed_dates"])
        closed_by_year[year] = closed
    return closed_by_year


def _as_date(value: date | str) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)
