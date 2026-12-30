"""Tests for trading calendar."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

import _bootstrap  # noqa: F401

from marketreview.calendar import CalendarUnavailableError, TradingCalendar


class TestTradingCalendar(unittest.TestCase):
    def setUp(self) -> None:
        self.calendar = TradingCalendar()

    def test_weekend_is_not_trading_day(self) -> None:
        self.assertFalse(self.calendar.is_trading_day("2026-08-22"))

    def test_weekday_without_holiday_is_trading_day(self) -> None:
        self.assertTrue(self.calendar.is_trading_day("2026-08-21"))

    def test_holiday_is_not_trading_day(self) -> None:
        self.assertFalse(self.calendar.is_trading_day("2026-01-01"))

    def test_previous_trading_day(self) -> None:
        self.assertEqual(
            self.calendar.previous_trading_day("2026-08-21").isoformat(),
            "2026-08-20",
        )

    def test_a_share_markets_share_2027_holidays(self) -> None:
        for market in ("sh", "sz", "bj"):
            self.assertFalse(self.calendar.is_trading_day("2027-01-01", market))
            self.assertTrue(self.calendar.is_trading_day("2027-01-04", market))
            self.assertFalse(self.calendar.is_trading_day("2027-02-05", market))
            self.assertEqual(
                self.calendar.previous_trading_day("2027-02-15", market),
                date(2027, 2, 4),
            )
            self.assertFalse(self.calendar.is_trading_day("2027-09-15", market))
            self.assertTrue(self.calendar.is_trading_day("2027-09-16", market))
            self.assertEqual(
                self.calendar.previous_trading_day("2027-01-04", market),
                date(2026, 12, 31),
            )

    def test_2027_a_share_and_hk_disagree_on_known_days(self) -> None:
        self.assertFalse(self.calendar.is_trading_day("2027-02-05", "sh"))
        self.assertTrue(self.calendar.is_trading_day("2027-02-05", "hk"))
        self.assertTrue(self.calendar.is_trading_day("2027-09-15", "hk"))
        self.assertFalse(self.calendar.is_trading_day("2027-09-16", "hk"))
        self.assertFalse(self.calendar.is_trading_day("2027-02-08", "hk"))
        for day in ("2027-02-05", "2027-12-24", "2027-12-31"):
            self.assertTrue(self.calendar.is_trading_day(day, "hk"))

    def test_2027_full_year_counts(self) -> None:
        self.assertEqual(self._trading_day_count(2027, "sh"), 243)
        self.assertEqual(self._trading_day_count(2027, "hk"), 248)

    def test_missing_year_raises(self) -> None:
        with self.assertRaisesRegex(CalendarUnavailableError, "2028"):
            self.calendar.is_trading_day("2028-01-04")
        with self.assertRaisesRegex(CalendarUnavailableError, "2028"):
            self.calendar.is_trading_day("2028-01-04", "hk")

    def _trading_day_count(self, year: int, market: str) -> int:
        cursor = date(year, 1, 1)
        end = date(year, 12, 31)
        count = 0
        while cursor <= end:
            if self.calendar.is_trading_day(cursor, market):
                count += 1
            cursor += timedelta(days=1)
        return count


if __name__ == "__main__":
    unittest.main()
