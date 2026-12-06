"""同花顺板块字典的只读查询：按当日收盘涨停名单现算圈组。

字典只提供行业/概念资格存货。查询结果**不**写入事件 `sectors`。
事件上的 `sectors` 改记当日市场主叙事主题词，由 Agent 按 skill 流程写入。
炸板和跌停不参与字典圈组查询。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from .stock_boards import StockBoard, load_stock_boards, stock_board_version_as_dict

BROAD_CONCEPTS = frozenset(
    {
        "融资融券",
        "沪股通",
        "深股通",
        "国企改革",
        "央企国企改革",
        "华为概念",
        "专精特新",
        "创投",
        "乡村振兴",
        "粤港澳大湾区",
    }
)
_MARKET_SUFFIX = {"sh": "SH", "sz": "SZ", "bj": "BJ"}


class _DayReader(Protocol):
    def read_day(self, trade_date: str, previous_trade_date: str | None) -> Any: ...


@dataclass(frozen=True)
class PoolStock:
    market: str
    code: str
    name: str


@dataclass(frozen=True)
class SectorGroup:
    sectors: tuple[str, ...]
    members: tuple[PoolStock, ...]

    @property
    def size(self) -> int:
        return len(self.members)


@dataclass(frozen=True)
class SectorClassification:
    groups: tuple[SectorGroup, ...]
    sectors_by_stock: dict[tuple[str, str], tuple[str, ...]]
    missing: tuple[PoolStock, ...]
    stocks: tuple[PoolStock, ...]


@dataclass(frozen=True)
class _Resolved:
    stock: PoolStock
    concepts: frozenset[str]
    industry_l2: str


def dictionary_code(market: str, code: str) -> str | None:
    suffix = _MARKET_SUFFIX.get(market)
    if suffix is None or len(code) != 6 or not code.isdigit():
        return None
    return f"{code}.{suffix}"


def filtered_concepts(board: StockBoard) -> frozenset[str]:
    industries = {board.industry_l1, board.industry_l2, board.industry_l3}
    return frozenset(
        concept
        for concept in board.concepts
        if concept not in BROAD_CONCEPTS and concept not in industries
    )


def classify_limit_ups(
    stocks: Sequence[PoolStock],
    boards: Mapping[str, StockBoard],
) -> SectorClassification:
    """只对传入的收盘涨停做字典圈组。调用方负责排除炸板和跌停。结果不落库。"""
    resolved: list[_Resolved] = []
    missing: list[PoolStock] = []
    ordered: list[PoolStock] = []
    seen: set[tuple[str, str]] = set()
    for stock in stocks:
        key = (stock.market, stock.code)
        if key in seen:
            continue
        seen.add(key)
        ordered.append(stock)
        board_code = dictionary_code(stock.market, stock.code)
        board = boards.get(board_code) if board_code is not None else None
        if board is None:
            missing.append(stock)
            continue
        resolved.append(
            _Resolved(stock=stock, concepts=filtered_concepts(board), industry_l2=board.industry_l2)
        )

    by_key = {(item.stock.market, item.stock.code): item for item in resolved}
    members_by_concept: dict[str, set[tuple[str, str]]] = {}
    for item in resolved:
        key = (item.stock.market, item.stock.code)
        for concept in item.concepts:
            members_by_concept.setdefault(concept, set()).add(key)

    # 2 只及以上：相同成员集合并成一组，属性是全体概念的交集。
    # 只有 1 只：每个概念单独成组，只写这一个概念，不把该股其余概念并进交集。
    candidates: list[tuple[frozenset[tuple[str, str]], tuple[str, ...]]] = []
    seen_multi: set[frozenset[tuple[str, str]]] = set()
    for concept, keys in members_by_concept.items():
        member_set = frozenset(keys)
        if len(member_set) == 1:
            candidates.append((member_set, (concept,)))
            continue
        if member_set in seen_multi:
            continue
        seen_multi.add(member_set)
        intersection = frozenset.intersection(*(by_key[key].concepts for key in member_set))
        candidates.append((member_set, tuple(sorted(intersection))))

    # 全部成员已被更大组覆盖的子集不单列。去掉这些成员后只剩 1 只的组仍保留。
    kept = [
        candidate
        for candidate in candidates
        if not any(candidate[0] < other[0] for other in candidates)
    ]

    sectors_by_stock: dict[tuple[str, str], tuple[str, ...]] = {}
    for item in resolved:
        key = (item.stock.market, item.stock.code)
        containing = [candidate for candidate in kept if key in candidate[0]]
        if not containing:
            sectors_by_stock[key] = (item.industry_l2,) if item.industry_l2 else ()
            continue
        max_size = max(len(candidate[0]) for candidate in containing)
        chosen = sorted(
            (candidate for candidate in containing if len(candidate[0]) == max_size),
            key=lambda candidate: candidate[1],
        )
        labels: list[str] = []
        for _member_set, sectors in chosen:
            for label in sectors:
                if label not in labels:
                    labels.append(label)
        sectors_by_stock[key] = tuple(labels)

    for stock in missing:
        sectors_by_stock[(stock.market, stock.code)] = ()

    groups: list[SectorGroup] = []
    for member_set, sectors in kept:
        is_max_for_someone = False
        for key in member_set:
            member_max = max(len(other[0]) for other in kept if key in other[0])
            if member_max == len(member_set):
                is_max_for_someone = True
                break
        if not is_max_for_someone:
            continue
        members = tuple(
            by_key[key].stock
            for key in sorted(member_set, key=lambda item: (item[0], item[1]))
        )
        groups.append(SectorGroup(sectors=sectors, members=members))
    groups.sort(key=lambda group: (-group.size, group.sectors))

    return SectorClassification(
        groups=tuple(groups),
        sectors_by_stock=sectors_by_stock,
        missing=tuple(sorted(missing, key=lambda stock: (stock.market, stock.code))),
        stocks=tuple(ordered),
    )


def query_saved_limit_up_board_groups(
    repo: _DayReader | Any,
    trade_date: str,
) -> dict[str, Any]:
    """读取当日已保存的收盘涨停，按板块字典现算圈组；只返回结果，永不写库。"""
    day = repo.read_day(trade_date, None)
    pool = [
        PoolStock(event.market, event.code, event.name)
        for event in day.events
        if event.direction == "up" and event.closed_at_limit
    ]
    result = classify_limit_ups(pool, load_stock_boards())
    return _report(trade_date, result)


def apply_saved_limit_up_sectors(
    repo: _DayReader | Any,
    trade_date: str,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """兼容旧调用名：始终只查询、不写回事件 `sectors`。`dry_run` 被忽略。"""
    del dry_run  # 保留参数签名，避免旧测试/调用方立刻炸掉；写库路径已拆除。
    return query_saved_limit_up_board_groups(repo, trade_date)


def _report(
    trade_date: str,
    result: SectorClassification,
) -> dict[str, Any]:
    names = {(stock.market, stock.code): stock.name for stock in result.stocks}
    assignments = []
    for key in sorted(result.sectors_by_stock):
        market, code = key
        assignments.append(
            {
                "market": market,
                "code": code,
                "name": names.get(key, ""),
                "boards": list(result.sectors_by_stock[key]),
            }
        )
    return {
        "trade_date": trade_date,
        "dry_run": True,
        "written": False,
        "dictionary_version": stock_board_version_as_dict(),
        "group_count": len(result.groups),
        "groups": [
            {
                "boards": list(group.sectors),
                "count": group.size,
                "members": [
                    {"market": member.market, "code": member.code, "name": member.name}
                    for member in group.members
                ],
            }
            for group in result.groups
        ],
        "assignments": assignments,
        "missing": [
            {"market": stock.market, "code": stock.code, "name": stock.name}
            for stock in result.missing
        ],
    }
