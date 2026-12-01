"""连板选股口径：空结果、并列、一排边界、炸板排除。"""

from __future__ import annotations

import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from streakpicker.pick import PickError, pick  # noqa: E402
import cli  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "get_mixed.json"
LEADER_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "get_leader_priority.json"
SKILL = Path(__file__).resolve().parents[1] / "SKILL.md"


def _names(result: dict) -> set[str]:
    found = {result["leaders"]["market"]["name"]}
    for bucket in (result["row1"], result["row2"], result["leaders"]["sectors"], result["leaders"]["intraday"]):
        for item in bucket:
            if item.get("name"):
                found.add(item["name"])
    return found


def _stock(**overrides: object) -> dict:
    base = {
        "market": "sh",
        "code": "600000",
        "name": "测试股份",
        "direction": "up",
        "closed_at_limit": True,
        "limit_rate_bp": 1000,
        "streak_height": 1,
        "sectors": ["题材"],
        "first_limit_time": "10:00:00",
        "seal_ratio": 0.2,
        "seal_amount": 10_000_000,
        "close_price": 10,
        "stock_float_market_cap": 2_000_000_000,
    }
    base.update(overrides)
    return base


def _data(stocks: list[dict], *, review: dict | None = None, events: list | None = None) -> dict:
    return {
        "review": {} if review is None else review,
        "events": events if events is not None else [{"code": "placeholder"}],
        "ladder": {
            "groups": [{"streak_height": 1, "count": len(stocks), "stocks": stocks}] if stocks else [],
            "broken_limit_up": [],
            "opened_limit_down": [],
            "closed_limit_down": [],
        },
    }


class MixedFixtureTest(unittest.TestCase):
    def test_fixture_classifies_sectors_leaders_and_rows(self) -> None:
        result = pick(json.loads(FIXTURE.read_text(encoding="utf-8")))

        self.assertEqual(result["status"], "ok")
        self.assertEqual(
            [item["theme"] for item in result["strong_sectors"]],
            ["机器人", "算力", "军工"],
        )
        robot = result["strong_sectors"][0]
        self.assertEqual(robot["limit_up_count"], 3)
        self.assertEqual(robot["max_streak"], 4)
        self.assertEqual(robot["earliest_limit_time"], "09:31:00")
        self.assertEqual(robot["seal_amount_sum"], 330_000_000)
        self.assertIn("3.30亿元", robot["basis"])
        self.assertNotIn("冷门", [item["theme"] for item in result["strong_sectors"]])

        self.assertEqual(result["leaders"]["market"]["code"], "600001")
        self.assertEqual(
            [item["code"] for item in result["leaders"]["sectors"]],
            ["600001", "600003", "600004"],
        )
        self.assertEqual(
            [item["code"] for item in result["leaders"]["intraday"]],
            ["600001", "600003", "600004"],
        )
        self.assertTrue(all(item["market"] and item["code"] for item in result["leaders"]["sectors"]))

        self.assertEqual([item["code"] for item in result["row1"]], ["600004", "600002"])
        self.assertEqual([item["code"] for item in result["row2"]], ["000001", "300001"])
        self.assertEqual(result["row1"][0]["limit_rate_bp"], 1000)
        self.assertLess(result["row1"][0]["close_price"], 30)
        self.assertEqual(result["row2"][0]["close_price"], 35)
        self.assertEqual(result["row2"][1]["limit_rate_bp"], 2000)
        self.assertNotIn("000010", [item["code"] for item in result["row1"] + result["row2"]])
        self.assertNotIn("600099", [item["code"] for item in result["row1"] + result["row2"]])
        self.assertNotIn("row1_total", result)
        self.assertNotIn("row2_total", result)
        self.assertNotIn("unclassified_total", result)
        self.assertEqual([item["code"] for item in result["unclassified_rows"]], ["600003"])
        self.assertEqual(result["unclassified_rows"][0]["missing_fields"], ["stock_float_market_cap"])
        self.assertIsNone(result["unclassified_rows"][0]["seal_to_float_ratio"])
        self.assertIn("数据缺失：个股流通市值", result["unclassified_rows"][0]["basis"])
        self.assertEqual(result["row1"][0]["seal_ratio"], 0.3333)
        self.assertEqual(result["row1"][0]["seal_ratio_rank"], 2)
        self.assertEqual(result["row1"][0]["seal_amount_rank"], 4)
        self.assertEqual(
            result["row1"][0]["line"],
            "军工首板 `600004`，1板，军工，15.00元，流通市值80.00亿元，封成比33.33%（第2），封单额5000.00万元（第4）",
        )
        self.assertNotIn(" sh ", result["row1"][0]["line"])
        self.assertNotIn(" sz ", result["row1"][0]["line"])
        self.assertEqual(
            result["strong_sectors"][0]["line"],
            "机器人（涨停 3，最高 4 板）",
        )
        self.assertEqual(result["leaders"]["market"]["seal_ratio_rank"], 1)
        self.assertAlmostEqual(result["row1"][0]["seal_to_float_ratio"], 50_000_000 / 8_000_000_000)
        self.assertIn("40.00%", result["leaders"]["market"]["basis"])

        names = _names(result)
        self.assertNotIn("炸板股份", names)
        self.assertNotIn("跌停股份", names)
        self.assertNotIn("600001", [item["code"] for item in result["row1"] + result["row2"]])


class EmptyResultTest(unittest.TestCase):
    def test_no_record_when_review_and_events_are_empty(self) -> None:
        result = pick({"review": None, "events": [], "ladder": {"groups": []}})
        self.assertEqual(result["status"], "no_record")
        self.assertEqual(result["message"], "库内无记录")

    def test_events_without_closed_limit_up_are_not_a_missing_record(self) -> None:
        result = pick(
            {
                "review": None,
                "events": [{"market": "sz", "code": "000002", "direction": "up"}],
                "ladder": {"groups": [], "broken_limit_up": [_stock(code="000002", name="炸板股份", closed_at_limit=False)]},
            }
        )
        self.assertEqual(result["status"], "no_closed_limit_up")
        self.assertEqual(result["message"], "库内无收盘涨停事件")

    def test_saved_review_without_limit_up_is_not_a_missing_record(self) -> None:
        result = pick({"review": {"turnover_amount_sh": 1}, "events": [], "ladder": {"groups": []}})
        self.assertEqual(result["status"], "no_closed_limit_up")

    def test_null_events_behaves_like_empty_events(self) -> None:
        result = pick({"review": None, "events": None, "ladder": {"groups": []}})
        self.assertEqual(result["status"], "no_record")


class TieBreakTest(unittest.TestCase):
    def test_equal_business_keys_use_market_then_code(self) -> None:
        result = pick(
            _data(
                [
                    _stock(market="sz", code="000002", name="后排", streak_height=5, first_limit_time="09:30:00", seal_ratio=0.5, seal_amount=100),
                    _stock(market="sh", code="600010", name="同键后码", streak_height=5, first_limit_time="09:30:00", seal_ratio=0.5, seal_amount=100),
                    _stock(market="sh", code="600001", name="同键前码", streak_height=5, first_limit_time="09:30:00", seal_ratio=0.5, seal_amount=100),
                ]
            )
        )
        leader = result["leaders"]["market"]
        self.assertEqual((leader["market"], leader["code"]), ("sh", "600001"))
        self.assertEqual(
            [(item["market"], item["code"]) for item in leader["tied"]],
            [("sh", "600010"), ("sz", "000002")],
        )

    def test_missing_business_keys_basis_states_all_missing(self) -> None:
        result = pick(
            _data(
                [
                    _stock(market="sz", code="000002", name="日出东方", streak_height=5, first_limit_time=None, seal_ratio=None, seal_amount=None),
                    _stock(market="sh", code="600327", name="大东方", streak_height=5, first_limit_time=None, seal_ratio=None, seal_amount=None),
                ]
            )
        )
        leader = result["leaders"]["market"]
        self.assertEqual((leader["market"], leader["code"]), ("sh", "600327"))
        self.assertEqual(
            leader["basis"],
            "5板，首次涨停时间、封成比、封单额均缺失；按 market/code 顺序展示，其余同高度股票为 sz 000002 日出东方",
        )

    def test_partially_missing_keys_keep_comparison_wording(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600002", name="有时间", streak_height=5, first_limit_time="09:30:00", seal_ratio=None, seal_amount=None),
                    _stock(code="600001", name="缺时间", streak_height=5, first_limit_time=None, seal_ratio=None, seal_amount=None),
                ]
            )
        )
        leader = result["leaders"]["market"]
        self.assertEqual(leader["code"], "600002")
        self.assertIn("按首次涨停时间、封成比、封单额、market、code 取本只", leader["basis"])

    def test_intraday_leader_uses_seal_ratio_when_time_ties(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="封成比低", first_limit_time="09:31:00", seal_ratio=0.1, seal_amount=9),
                    _stock(code="600002", name="封成比高", first_limit_time="09:31:00", seal_ratio=0.8, seal_amount=1),
                ]
            )
        )
        intraday = result["leaders"]["intraday"][0]
        self.assertEqual(intraday["code"], "600002")
        self.assertIn("同一涨停时间还有 sh 600001 封成比低", intraday["basis"])
        self.assertNotIn("同高度还有", intraday["basis"])

    def test_intraday_leader_stays_undetermined_when_every_time_is_missing(self) -> None:
        result = pick(_data([_stock(first_limit_time=None), _stock(code="600001", first_limit_time=None)]))
        intraday = result["leaders"]["intraday"][0]
        self.assertTrue(intraday["undetermined"])
        self.assertIsNone(intraday["code"])
        self.assertIsNone(intraday["streak_height"])
        self.assertEqual(intraday["tied"], [])
        self.assertEqual(intraday["basis"], "数据缺失，无法判定")
        self.assertEqual(result["leaders"]["market"]["code"], "600000")

    def test_fewer_than_three_themes_are_all_listed(self) -> None:
        result = pick(_data([_stock(sectors=["只有一个"])]))
        self.assertEqual([item["theme"] for item in result["strong_sectors"]], ["只有一个"])

    def test_empty_sectors_skip_grouping_and_rows_but_join_market_leader(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="有板块", sectors=["有板块"], streak_height=2),
                    _stock(code="600002", name="无板块", sectors=[], streak_height=5),
                    _stock(code="600003", name="null板块", sectors=None, streak_height=1),
                ]
            )
        )
        self.assertEqual([item["theme"] for item in result["strong_sectors"]], ["有板块"])
        self.assertEqual(result["leaders"]["market"]["code"], "600002")
        self.assertIn("无板块", result["leaders"]["market"]["line"])
        self.assertEqual([item["code"] for item in result["row1"]], ["600001"])
        self.assertEqual(result["row2"], [])
        self.assertEqual(result["unclassified_rows"], [])
        self.assertEqual(result["status"], "ok")

    def test_identical_sector_keys_break_by_unicode_code_point(self) -> None:
        stocks = [
            _stock(code=f"60000{index}", name=theme, sectors=[theme], first_limit_time="09:30:00", seal_amount=100)
            for index, theme in enumerate("甲乙丙丁")
        ]
        result = pick(_data(stocks))
        self.assertEqual([item["theme"] for item in result["strong_sectors"]], ["丁", "丙", "乙"])

    def test_missing_sector_time_and_seal_rank_after_present_values(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", sectors=["有时间"], first_limit_time="10:00:00", seal_amount=None),
                    _stock(code="600002", sectors=["无时间"], first_limit_time=None, seal_amount=999),
                ]
            )
        )
        self.assertEqual([item["theme"] for item in result["strong_sectors"]], ["有时间", "无时间"])

        result = pick(
            _data(
                [
                    _stock(code="600001", sectors=["有封单"], first_limit_time="10:00:00", seal_amount=1),
                    _stock(code="600002", sectors=["无封单"], first_limit_time="10:00:00", seal_amount=None),
                ]
            )
        )
        self.assertEqual([item["theme"] for item in result["strong_sectors"]], ["有封单", "无封单"])

    def test_duplicate_reason_counts_once_and_two_reasons_count_in_both(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", sectors=["机器人", "机器人"]),
                    _stock(code="600002", sectors=["机器人", "算力"]),
                ]
            )
        )
        counts = {item["theme"]: item["limit_up_count"] for item in result["strong_sectors"]}
        self.assertEqual(counts, {"机器人": 2, "算力": 1})

    def test_shared_attribute_labels_take_one_strong_sector(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="甲", sectors=["网络游戏", "手机游戏"]),
                    _stock(code="600002", name="乙", sectors=["手机游戏", "网络游戏"]),
                    _stock(code="600003", name="丙", sectors=["乙组"]),
                    _stock(code="600004", name="丁", sectors=["乙组"]),
                    _stock(code="600005", name="戊", sectors=["丙组"]),
                ]
            )
        )
        self.assertEqual(
            [item["theme"] for item in result["strong_sectors"]],
            ["乙组", "手机游戏、网络游戏", "丙组"],
        )
        self.assertEqual(result["strong_sectors"][1]["limit_up_count"], 2)
        codes = {item["code"] for item in result["row1"] + result["row2"]}
        self.assertIn("600001", codes)
        self.assertIn("600005", codes)

    def test_solo_stock_keeps_each_label_as_its_own_sector(self) -> None:
        result = pick(_data([_stock(code="600001", sectors=["碳中和", "净水概念"])]))
        self.assertEqual(
            [item["theme"] for item in result["strong_sectors"]],
            ["净水概念", "碳中和"],
        )
        self.assertTrue(all(item["limit_up_count"] == 1 for item in result["strong_sectors"]))

    def test_tied_groups_stay_separate_when_membership_differs(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", sectors=["AI应用", "芯片概念"]),
                    _stock(code="600002", sectors=["AI应用"]),
                    _stock(code="600003", sectors=["AI应用"]),
                    _stock(code="600004", sectors=["AI应用"]),
                    _stock(market="sz", code="000001", sectors=["芯片概念"]),
                    _stock(market="sz", code="000002", sectors=["芯片概念"]),
                    _stock(market="sz", code="000003", sectors=["芯片概念"]),
                ]
            )
        )
        counts = {item["theme"]: item["limit_up_count"] for item in result["strong_sectors"]}
        self.assertEqual(counts, {"AI应用": 4, "芯片概念": 4})

    def test_sector_seal_sum_uses_present_values_only(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", sectors=["部分缺"], first_limit_time="09:30:00", seal_amount=100_000_000),
                    _stock(code="600002", sectors=["部分缺"], first_limit_time="10:00:00", seal_amount=None),
                    _stock(code="600003", sectors=["全部有"], first_limit_time="09:30:00", seal_amount=90_000_000),
                    _stock(code="600004", sectors=["全部有"], first_limit_time="10:00:00", seal_amount=90_000_000),
                ]
            )
        )
        sectors = {item["theme"]: item for item in result["strong_sectors"]}
        self.assertEqual(sectors["部分缺"]["seal_amount_sum"], 100_000_000)
        self.assertEqual(sectors["全部有"]["seal_amount_sum"], 180_000_000)

    def test_invalid_reasons_type_is_an_error(self) -> None:
        with self.assertRaises(PickError):
            pick(_data([_stock(sectors=0)]))

    def test_non_finite_numbers_are_rejected(self) -> None:
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=bad):
                with self.assertRaises(PickError):
                    pick(_data([_stock(seal_ratio=bad)]))
        with self.assertRaises(PickError):
            pick(_data([_stock(seal_amount=float("inf"))]))


class RowBoundaryTest(unittest.TestCase):
    def test_row1_requires_price_below_30_cap_below_100_yi_and_10cm(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="30元", close_price=30, seal_ratio=0.1),
                    _stock(code="600002", name="100亿", close_price=10, stock_float_market_cap=10_000_000_000, seal_ratio=0.2),
                    _stock(code="300001", name="20cm", market="sz", limit_rate_bp=2000, seal_ratio=0.9),
                    _stock(code="600003", name="小盘", close_price=10, stock_float_market_cap=2_000_000_000, seal_ratio=0.3),
                ]
            )
        )
        self.assertEqual([item["code"] for item in result["row1"]], ["600003"])
        self.assertEqual([item["code"] for item in result["row2"]], ["300001", "600002", "600001"])

    def test_null_seal_ratio_sorts_after_a_present_value(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="有比值", streak_height=3, first_limit_time="09:30:00", seal_ratio=0.01, seal_amount=1),
                    _stock(code="600002", name="缺比值", streak_height=3, first_limit_time="09:30:00", seal_ratio=None, seal_amount=999),
                ]
            )
        )
        self.assertEqual(result["leaders"]["market"]["code"], "600001")
        self.assertEqual(result["leaders"]["market"]["seal_ratio"], 0.01)

    def test_missing_row_field_is_unclassified_even_with_a_high_price(self) -> None:
        result = pick(_data([_stock(close_price=35, stock_float_market_cap=None)]))
        self.assertEqual(result["row1"], [])
        self.assertEqual(result["row2"], [])
        self.assertEqual([item["code"] for item in result["unclassified_rows"]], ["600000"])
        self.assertEqual(result["unclassified_rows"][0]["missing_fields"], ["stock_float_market_cap"])

    def test_zero_float_cap_is_unclassified_and_ratio_stays_null(self) -> None:
        result = pick(_data([_stock(stock_float_market_cap=0, seal_amount=10_000_000, seal_ratio=0.2)]))
        self.assertEqual(result["row1"], [])
        self.assertEqual(result["row2"], [])
        row = result["unclassified_rows"][0]
        self.assertIsNone(row["seal_to_float_ratio"])
        self.assertEqual(row["seal_ratio"], 0.2)
        self.assertIn("个股流通市值为 0", row["basis"])


class MissingRowDataTest(unittest.TestCase):
    def test_all_first_and_second_boards_missing_fields_leave_rows_empty(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="首板缺值", streak_height=1, close_price=None, stock_float_market_cap=None),
                    _stock(code="600002", name="二板缺值", streak_height=2, close_price=None, stock_float_market_cap=None),
                    _stock(code="600003", name="总龙头", streak_height=5, close_price=None, stock_float_market_cap=None),
                ]
            )
        )
        self.assertEqual(result["status"], "unclassifiable_rows")
        self.assertEqual(
            result["message"],
            "首板和二板的收盘价、个股流通市值未保存，共2只，无法分排",
        )
        self.assertEqual(result["row1"], [])
        self.assertEqual(result["row2"], [])
        self.assertEqual([item["code"] for item in result["unclassified_rows"]], ["600001", "600002"])
        self.assertEqual(result["leaders"]["market"]["code"], "600003")

    def test_unclassifiable_message_names_only_the_missing_fields(self) -> None:
        result = pick(_data([_stock(stock_float_market_cap=None)]))
        self.assertEqual(result["status"], "unclassifiable_rows")
        self.assertEqual(result["message"], "首板和二板的个股流通市值未保存，共1只，无法分排")

    def test_pool_without_first_or_second_boards_is_reported(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="三板", streak_height=3, close_price=None, stock_float_market_cap=None),
                    _stock(code="600002", name="四板", streak_height=4, close_price=None, stock_float_market_cap=None),
                ]
            )
        )
        self.assertEqual(result["status"], "no_row_candidates")
        self.assertEqual(result["message"], "候选池内没有首板或二板")
        self.assertEqual(result["row1"], [])
        self.assertEqual(result["row2"], [])
        self.assertEqual(result["unclassified_rows"], [])
        self.assertEqual(result["leaders"]["market"]["code"], "600002")

    def test_some_missing_rows_are_listed_next_to_classified_rows(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="能进一排", streak_height=1),
                    _stock(code="600002", name="明确二排", streak_height=1, close_price=35),
                    _stock(code="600003", name="缺市值", streak_height=2, stock_float_market_cap=None),
                ]
            )
        )
        self.assertEqual(result["status"], "ok")
        self.assertIsNone(result["message"])
        self.assertEqual([item["code"] for item in result["row1"]], ["600001"])
        self.assertEqual([item["code"] for item in result["row2"]], ["600002"])
        self.assertEqual([item["code"] for item in result["unclassified_rows"]], ["600003"])


class RowDisplayLimitTest(unittest.TestCase):
    def test_row1_is_capped_at_three_by_strength_order(self) -> None:
        stocks = [
            _stock(code=f"60000{index}", name=f"首板{index}", first_limit_time=f"09:3{index}:00")
            for index in range(5)
        ]
        stocks.append(_stock(code="600010", name="二板", streak_height=2, first_limit_time="14:00:00"))
        stocks.append(_stock(code="600099", name="三板", streak_height=3, first_limit_time="09:25:00"))
        result = pick(_data(stocks))
        self.assertEqual(len(result["row1"]), 3)
        self.assertEqual(
            [item["code"] for item in result["row1"]],
            ["600000", "600001", "600002"],
        )
        self.assertEqual(
            [item["code"] for item in result["row2"]],
            ["600003", "600004", "600010"],
        )
        self.assertTrue(
            {item["code"] for item in result["row1"]}.isdisjoint(
                item["code"] for item in result["row2"]
            )
        )

    def test_unclassified_is_capped_without_a_total(self) -> None:
        unclassified_stocks = [
            _stock(code=f"60002{index}", name=f"缺值{index}", stock_float_market_cap=None)
            for index in range(5)
        ]
        result = pick(_data(unclassified_stocks))
        self.assertEqual(result["status"], "unclassifiable_rows")
        self.assertEqual(result["row1"], [])
        self.assertEqual(result["row2"], [])
        self.assertEqual(len(result["unclassified_rows"]), 3)
        self.assertNotIn("unclassified_total", result)
        self.assertEqual(
            [item["code"] for item in result["unclassified_rows"]],
            ["600020", "600021", "600022"],
        )


class StrengthOrderTest(unittest.TestCase):
    def test_row1_keeps_only_10cm_and_sorts_by_strength(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600099", name="三板", streak_height=3, first_limit_time="09:20:00", seal_ratio=0.01),
                    _stock(code="300001", name="20cm高封成", limit_rate_bp=2000, streak_height=1, seal_ratio=0.9),
                    _stock(code="600001", name="10cm首板", limit_rate_bp=1000, streak_height=1, seal_ratio=0.9),
                    _stock(code="600002", name="10cm二板", limit_rate_bp=1000, streak_height=2, seal_ratio=0.01),
                ]
            )
        )
        self.assertEqual([item["code"] for item in result["row1"]], ["600001", "600002"])
        self.assertEqual([item["code"] for item in result["row2"]], ["300001"])

    def test_fewer_than_three_10cm_names_do_not_backfill_other_limits(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="10cm弱", limit_rate_bp=1000, seal_ratio=0.01),
                    _stock(code="300001", name="20cm强", limit_rate_bp=2000, seal_ratio=0.9),
                    _stock(code="300002", name="30cm次强", limit_rate_bp=3000, seal_ratio=0.8),
                ]
            )
        )
        self.assertEqual([item["code"] for item in result["row1"]], ["600001"])
        self.assertEqual([item["code"] for item in result["row2"]], ["300001", "300002"])

    def test_row2_uses_strength_only_and_can_keep_a_10cm_name(self) -> None:
        stocks = [
            _stock(code=f"60000{index}", limit_rate_bp=1000, seal_ratio=0.5, first_limit_time=f"09:3{index}:00")
            for index in range(3)
        ]
        stocks.append(_stock(code="600099", streak_height=3, first_limit_time="09:15:00", seal_ratio=0.01))
        stocks.append(_stock(code="300001", limit_rate_bp=2000, seal_ratio=0.99, first_limit_time="09:25:00"))
        stocks.append(_stock(code="600009", limit_rate_bp=1000, seal_ratio=0.01, first_limit_time="09:20:00"))
        result = pick(_data(stocks))
        row1 = [item["code"] for item in result["row1"]]
        row2 = [item["code"] for item in result["row2"]]
        self.assertEqual(row1, ["600000", "600001", "600002"])
        self.assertEqual(row2, ["300001", "600009"])
        self.assertTrue(set(row1).isdisjoint(row2))

    def test_absolute_seal_breaks_a_tie_of_both_ratios_before_time(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600099", name="三板", streak_height=3, first_limit_time="09:20:00"),
                    _stock(
                        code="600001",
                        seal_ratio=0.2,
                        seal_amount=10_000_000,
                        stock_float_market_cap=2_000_000_000,
                        first_limit_time="09:25:00",
                    ),
                    _stock(
                        code="600002",
                        seal_ratio=0.2,
                        seal_amount=20_000_000,
                        stock_float_market_cap=4_000_000_000,
                        first_limit_time="14:00:00",
                    ),
                ]
            )
        )
        self.assertEqual([item["code"] for item in result["row1"]], ["600002", "600001"])
        self.assertAlmostEqual(result["row1"][0]["seal_to_float_ratio"], 0.005)
        self.assertEqual(result["row1"][0]["seal_ratio"], 0.2)

    def test_equal_values_share_a_rank_and_the_line_omits_market(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="甲", seal_ratio=0.2, seal_amount=10_000_000),
                    _stock(code="600002", name="乙", seal_ratio=0.2, seal_amount=30_000_000),
                    _stock(
                        code="600003",
                        name="丙",
                        seal_ratio=0.1,
                        seal_amount=30_000_000,
                        sectors=[],
                        streak_height=5,
                    ),
                ]
            )
        )
        by_code = {item["code"]: item for item in result["row1"] + result["row2"]}
        self.assertNotIn("600003", by_code)
        self.assertEqual(by_code["600001"]["seal_ratio_rank"], 1)
        self.assertEqual(by_code["600002"]["seal_ratio_rank"], 1)
        self.assertEqual(result["leaders"]["market"]["code"], "600003")
        self.assertEqual(result["leaders"]["market"]["seal_ratio_rank"], 3)
        self.assertEqual(by_code["600002"]["seal_amount_rank"], 1)
        self.assertEqual(result["leaders"]["market"]["seal_amount_rank"], 1)
        self.assertEqual(by_code["600001"]["seal_amount_rank"], 3)
        self.assertEqual(
            result["leaders"]["market"]["line"],
            "丙 `600003`，5板，无板块，10.00元，流通市值20.00亿元，封成比10.00%（第3），封单额3000.00万元（第1）",
        )

    def test_tied_leader_line_names_the_other_stock_without_market(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="603366", name="日出东方", streak_height=5, sectors=["一般零售"]),
                    _stock(code="600327", name="大东方", streak_height=5, sectors=["一般零售"], first_limit_time="11:00:00"),
                ]
            )
        )
        self.assertEqual(
            result["leaders"]["market"]["line"],
            "日出东方 `603366`，5板，一般零售，10.00元，流通市值20.00亿元，"
            "封成比20.00%（第1），封单额1000.00万元（第1）（与大东方 `600327` 同高）",
        )

    def test_rows_stay_inside_strong_sectors_and_ignore_board_height(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="甲三板", sectors=["甲"], streak_height=3, seal_ratio=0.01),
                    _stock(code="600002", name="甲三板二", sectors=["甲"], streak_height=3, seal_ratio=0.01),
                    _stock(code="600003", name="甲首板", sectors=["甲"], streak_height=1, seal_ratio=0.2),
                    _stock(code="600004", name="乙二板弱", sectors=["乙"], streak_height=2, seal_ratio=0.05),
                    _stock(code="600005", name="乙三板", sectors=["乙"], streak_height=3, seal_ratio=0.01),
                    _stock(code="600006", name="丙首板", sectors=["丙"], streak_height=1, seal_ratio=0.15, limit_rate_bp=2000),
                    _stock(code="600007", name="丙三板", sectors=["丙"], streak_height=3, seal_ratio=0.01),
                    _stock(code="600008", name="冷门强封", sectors=["丁"], streak_height=1, seal_ratio=0.99),
                    _stock(code="600009", name="无板块", sectors=[], streak_height=1, seal_ratio=0.5),
                ]
            )
        )
        self.assertEqual([item["theme"] for item in result["strong_sectors"]], ["甲", "丙", "乙"])
        self.assertEqual([item["code"] for item in result["row1"]], ["600003", "600004"])
        self.assertEqual([item["code"] for item in result["row2"]], ["600006"])
        outside = {item["code"] for item in result["row1"] + result["row2"] + result["unclassified_rows"]}
        self.assertTrue({"600008", "600009"}.isdisjoint(outside))

    def test_one_strong_sector_tag_is_enough_and_the_stock_is_listed_once(self) -> None:
        stocks = [
            _stock(code="600010", name="跨板块", sectors=["甲", "冷门"], seal_ratio=0.8),
            _stock(code="600011", name="纯冷门", sectors=["冷门"], seal_ratio=0.99),
            _stock(code="600007", name="乙补", sectors=["乙"], streak_height=3, seal_ratio=0.01),
            _stock(code="600008", name="丙补", sectors=["丙"], streak_height=3, seal_ratio=0.01),
        ]
        for index, sector in enumerate(("甲", "乙", "丙")):
            stocks.append(_stock(code=f"60000{index * 2 + 1}", sectors=[sector], streak_height=3, seal_ratio=0.01))
            stocks.append(_stock(code=f"60000{index * 2 + 2}", sectors=[sector], streak_height=3, seal_ratio=0.01))
        result = pick(_data(stocks))
        self.assertEqual([item["theme"] for item in result["strong_sectors"]], ["丙", "乙", "甲"])
        self.assertEqual([item["code"] for item in result["row1"]], ["600010"])
        self.assertEqual(result["row2"], [])
        self.assertNotIn("600011", [item["code"] for item in result["row1"] + result["row2"] + result["unclassified_rows"]])

    def test_first_boards_outside_strong_sectors_leave_rows_empty(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", sectors=["甲"], streak_height=4),
                    _stock(code="600002", sectors=["甲"], streak_height=4),
                    _stock(code="600003", sectors=["乙"], streak_height=3),
                    _stock(code="600004", sectors=["乙"], streak_height=3),
                    _stock(code="600005", sectors=["丙"], streak_height=3),
                    _stock(code="600006", sectors=["丙"], streak_height=3),
                    _stock(code="600007", name="冷门首板", sectors=["丁"], streak_height=1, seal_ratio=0.9),
                ]
            )
        )
        self.assertEqual(result["status"], "no_row_candidates")
        self.assertEqual(result["message"], "强势板块内没有首板或二板")
        self.assertEqual([item["theme"] for item in result["strong_sectors"]], ["甲", "丙", "乙"])
        self.assertEqual(result["row1"], [])
        self.assertEqual(result["row2"], [])
        self.assertEqual(result["unclassified_rows"], [])
        self.assertEqual(result["leaders"]["market"]["streak_height"], 4)

    def test_missing_fields_outside_strong_sectors_stay_out_of_unclassified(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="甲首板", sectors=["甲"], streak_height=1),
                    _stock(code="600002", sectors=["甲"], streak_height=3),
                    _stock(code="600008", name="甲缺值", sectors=["甲"], streak_height=2, close_price=None),
                    _stock(code="600003", sectors=["乙"], streak_height=3),
                    _stock(code="600004", sectors=["乙"], streak_height=3),
                    _stock(code="600005", sectors=["丙"], streak_height=3),
                    _stock(code="600006", sectors=["丙"], streak_height=3),
                    _stock(code="600007", name="冷门缺值", sectors=["丁"], streak_height=1, stock_float_market_cap=None),
                ]
            )
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual([item["code"] for item in result["row1"]], ["600001"])
        self.assertEqual([item["code"] for item in result["unclassified_rows"]], ["600008"])
        self.assertNotIn("600007", [item["code"] for item in result["unclassified_rows"]])

    def test_missing_close_price_is_unclassified(self) -> None:
        result = pick(_data([_stock(close_price=None)]))
        self.assertEqual(result["row1"], [])
        self.assertEqual(result["row2"], [])
        self.assertEqual(result["unclassified_rows"][0]["missing_fields"], ["close_price"])


class LeaderPriorityTest(unittest.TestCase):
    def test_fixture_puts_qualified_leaders_ahead_of_stronger_names(self) -> None:
        result = pick(json.loads(LEADER_FIXTURE.read_text(encoding="utf-8")))

        self.assertEqual(
            [item["theme"] for item in result["strong_sectors"]],
            ["芯片概念", "储能", "人工智能"],
        )
        self.assertEqual(result["leaders"]["market"]["code"], "002685")
        self.assertEqual(
            [item["code"] for item in result["leaders"]["sectors"]],
            ["002685", "000533", "000521"],
        )
        self.assertEqual(
            [item["code"] for item in result["leaders"]["intraday"]],
            ["002685", "002451", "000521"],
        )
        self.assertEqual([item["code"] for item in result["row1"]], ["002451", "000521", "000533"])
        self.assertEqual([item["code"] for item in result["row2"]], ["603324", "002855", "002771"])
        self.assertNotIn("002685", [item["code"] for item in result["row1"] + result["row2"]])
        self.assertNotIn("002861", [item["code"] for item in result["row1"] + result["row2"]])
        self.assertNotIn("龙头", result["row1"][2]["line"])
        self.assertIn("封成比1.00%（第8）", result["row1"][2]["line"])

    def test_weak_leader_stays_ahead_of_a_stronger_filler(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="弱龙头", streak_height=2, first_limit_time="09:20:00", seal_ratio=0.05),
                    _stock(code="600002", name="强补位", streak_height=1, first_limit_time="09:30:00", seal_ratio=0.9),
                    _stock(code="600003", name="次强补位", streak_height=1, first_limit_time="09:40:00", seal_ratio=0.8),
                ]
            )
        )
        self.assertEqual([item["code"] for item in result["row1"]], ["600001", "600002", "600003"])
        self.assertEqual(result["row2"], [])

    def test_leader_missing_a_gate_leads_row2(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="高价龙头", streak_height=2, first_limit_time="09:20:00", close_price=40, seal_ratio=0.1),
                    _stock(code="600002", name="过门槛", streak_height=1, seal_ratio=0.9),
                    _stock(code="600003", name="也高价", streak_height=1, close_price=50, seal_ratio=0.8),
                ]
            )
        )
        self.assertEqual([item["code"] for item in result["row1"]], ["600002"])
        self.assertEqual([item["code"] for item in result["row2"]], ["600001", "600003"])

    def test_overflow_and_failed_gate_leaders_share_the_front_of_row2(self) -> None:
        stocks = [
            _stock(code="600001", name="甲弱龙头", sectors=["甲"], streak_height=2, first_limit_time="11:00:00", seal_ratio=0.05),
            _stock(code="600002", name="甲日内", sectors=["甲"], streak_height=1, first_limit_time="09:25:00", seal_ratio=0.8),
            _stock(code="600003", name="甲非龙头", sectors=["甲"], streak_height=1, first_limit_time="09:30:00", seal_ratio=0.95),
            _stock(code="600004", name="乙板块", sectors=["乙"], streak_height=2, first_limit_time="10:00:00", seal_ratio=0.7),
            _stock(code="600005", name="乙高价日内", sectors=["乙"], streak_height=1, first_limit_time="09:20:00", close_price=40, seal_ratio=0.5),
            _stock(code="600006", name="丙板块", sectors=["丙"], streak_height=2, first_limit_time="10:30:00", seal_ratio=0.6),
            _stock(code="600007", name="丙日内", sectors=["丙"], streak_height=1, first_limit_time="09:28:00", seal_ratio=0.65),
        ]
        result = pick(_data(stocks))
        self.assertEqual([item["code"] for item in result["row1"]], ["600002", "600004", "600007"])
        self.assertEqual([item["code"] for item in result["row2"]], ["600006", "600005", "600001"])
        self.assertNotIn("600003", [item["code"] for item in result["row1"] + result["row2"]])

    def test_tied_runner_up_does_not_take_a_leader_seat(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="点名龙头", streak_height=2, first_limit_time="09:30:00", seal_ratio=0.1),
                    _stock(code="600002", name="同高未点名", streak_height=2, first_limit_time="09:40:00", seal_ratio=0.9),
                    _stock(code="600003", name="首板", streak_height=1, first_limit_time="10:00:00", seal_ratio=0.5),
                ]
            )
        )
        self.assertEqual(result["leaders"]["market"]["code"], "600001")
        self.assertEqual([item["code"] for item in result["leaders"]["market"]["tied"]], ["600002"])
        self.assertEqual([item["code"] for item in result["row1"]], ["600001", "600002", "600003"])

    def test_one_stock_with_two_leader_roles_takes_one_seat(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="双龙头", streak_height=2, first_limit_time="09:25:00", seal_ratio=0.2),
                    _stock(code="600002", name="补位甲", streak_height=1, seal_ratio=0.9),
                    _stock(code="600003", name="补位乙", streak_height=1, seal_ratio=0.8),
                    _stock(code="600004", name="补位丙", streak_height=1, seal_ratio=0.7),
                ]
            )
        )
        self.assertEqual(result["leaders"]["sectors"][0]["code"], "600001")
        self.assertEqual(result["leaders"]["intraday"][0]["code"], "600001")
        self.assertEqual([item["code"] for item in result["row1"]], ["600001", "600002", "600003"])
        self.assertEqual([item["code"] for item in result["row2"]], ["600004"])

    def test_market_leader_outside_strong_sectors_stays_out_of_rows(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="无板块总龙头", sectors=[], streak_height=2, seal_ratio=0.99),
                    _stock(code="600002", name="板块里的首板", sectors=["有板块"], streak_height=1, seal_ratio=0.1),
                ]
            )
        )
        self.assertEqual(result["leaders"]["market"]["code"], "600001")
        self.assertEqual([item["code"] for item in result["row1"]], ["600002"])
        self.assertEqual(result["row2"], [])

    def test_leader_with_missing_fields_stays_unclassified(self) -> None:
        result = pick(
            _data(
                [
                    _stock(code="600001", name="缺封成比的龙头", streak_height=2, seal_ratio=None),
                    _stock(code="600002", name="能进一排", streak_height=1, seal_ratio=0.2),
                ]
            )
        )
        self.assertEqual(result["leaders"]["market"]["code"], "600001")
        self.assertEqual([item["code"] for item in result["row1"]], ["600002"])
        self.assertEqual(result["row2"], [])
        self.assertEqual([item["code"] for item in result["unclassified_rows"]], ["600001"])


class CliTest(unittest.TestCase):
    def test_pick_reads_get_envelope(self) -> None:
        payload = {"ok": True, "data": json.loads(FIXTURE.read_text(encoding="utf-8")), "error": None}
        buffer = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(payload))):
            with mock.patch("sys.stdout", buffer):
                code = cli.main(["pick", "--input", "-"])
        self.assertEqual(code, 0)
        output = json.loads(buffer.getvalue())
        self.assertTrue(output["ok"])
        self.assertEqual(output["data"]["leaders"]["market"]["code"], "600001")

    def test_pick_reads_input_file(self) -> None:
        import tempfile

        with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(FIXTURE.read_text(encoding="utf-8"))
            path = handle.name
        buffer = io.StringIO()
        with mock.patch("sys.stdout", buffer):
            code = cli.main(["pick", "--input", path])
        self.assertEqual(code, 0)
        output = json.loads(buffer.getvalue())
        self.assertTrue(output["ok"])
        self.assertEqual(output["data"]["leaders"]["market"]["code"], "600001")

    def test_missing_input_file_is_a_clean_error(self) -> None:
        buffer = io.StringIO()
        with mock.patch("sys.stdout", buffer):
            code = cli.main(["pick", "--input", "/nonexistent/get.json"])
        self.assertEqual(code, 1)
        output = json.loads(buffer.getvalue())
        self.assertFalse(output["ok"])
        self.assertEqual(output["error"]["code"], "PICK_FAILED")

    def test_failed_get_is_rejected(self) -> None:
        payload = {"ok": False, "data": None, "error": {"code": "REMOTE_UNAVAILABLE", "message": "超时"}}
        buffer = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(payload))):
            with mock.patch("sys.stdout", buffer):
                code = cli.main(["pick", "--input", "-"])
        self.assertEqual(code, 1)
        output = json.loads(buffer.getvalue())
        self.assertFalse(output["ok"])
        self.assertIn("REMOTE_UNAVAILABLE", output["error"]["message"])

    def test_invalid_json_is_a_clean_error(self) -> None:
        buffer = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("{not json")):
            with mock.patch("sys.stdout", buffer):
                code = cli.main(["pick", "--input", "-"])
        self.assertEqual(code, 1)
        output = json.loads(buffer.getvalue())
        self.assertFalse(output["ok"])
        self.assertEqual(output["error"]["code"], "PICK_FAILED")
        self.assertIn("不是合法 JSON", output["error"]["message"])

    def test_empty_input_is_a_clean_error(self) -> None:
        buffer = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("  \n")):
            with mock.patch("sys.stdout", buffer):
                code = cli.main(["pick", "--input", "-"])
        self.assertEqual(code, 1)
        output = json.loads(buffer.getvalue())
        self.assertFalse(output["ok"])
        self.assertIn("pick 输入为空", output["error"]["message"])

    def test_successful_get_without_data_is_a_clean_error(self) -> None:
        payload = {"ok": True, "data": None, "error": None}
        buffer = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(payload))):
            with mock.patch("sys.stdout", buffer):
                code = cli.main(["pick", "--input", "-"])
        self.assertEqual(code, 1)
        output = json.loads(buffer.getvalue())
        self.assertFalse(output["ok"])
        self.assertIn("缺少 data 对象", output["error"]["message"])

    def test_duplicate_stock_is_an_error(self) -> None:
        with self.assertRaises(PickError):
            pick(_data([_stock(), _stock()]))

    def test_duplicate_non_candidate_is_ignored(self) -> None:
        # 同一代码的非候选（未封板）不触发重复检查，也不进候选池
        result = pick(
            _data(
                [
                    _stock(),
                    _stock(closed_at_limit=False),
                ]
            )
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual([item["code"] for item in result["row1"]], ["600000"])


class SkillTextTest(unittest.TestCase):
    def test_skill_states_the_fixed_rules(self) -> None:
        text = SKILL.read_text(encoding="utf-8")
        for phrase in (
            "不是交易日",
            "库内无记录",
            "库内无收盘涨停事件",
            "不足 3 个则全部列出",
            "Unicode 码位",
            "scripts/cli.py",
            "market",
            "code",
            "数据缺失，无法判定",
            "seal_to_float_ratio",
            "不要写「共 N 只，取前 3」",
            "limit_rate_bp = 1000",
            "收盘价严格 < 30 元",
            "个股流通市值严格 < 100 亿",
            "照抄 `line`",
            "不写 `sh`",
            "封成比及排名",
            "强势板块内没有首板或二板",
            "不作为排序键",
            "过了这三道门槛的龙头优先占名额",
            "同一只股票同时是几类龙头，只占一个名额",
        ):
            self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
