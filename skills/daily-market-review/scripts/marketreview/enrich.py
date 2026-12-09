"""用东方财富涨停/炸板股池补齐涨停事件明细。

口径：
- 默认只补缺，不覆盖：明细字段当前为 None 时才写入；
- `--force`（默认关闭）时：东财有值则覆盖已有明细补缺字段；可用 `--fields` 限定要覆盖的字段（默认全部 5 个）；
- 只处理 direction=up：收盘涨停对涨停池，炸板对炸板池，按 6 位代码匹配；跌停不参与补缺，也不进未匹配；
- 不写 sectors：事件 sectors 记当日主题词，由 Agent 经 save-event-details 写入；东财 hybk 与同花顺字典都不写入；
- 不写 limit_up_reasons（东财池没有该字段；媒体涨停原因长句不进所属板块）；
- 连板数对账只报告、不改账；
- seal_amount 与东财 fund 双方均有值且相对偏差超过 ±1% 时记入警告（不因此失败）；告警只针对 seal_amount；
- force 覆盖用极小相对阈（FORCE_OVERWRITE_REL_EPS），与告警 ±1% 解耦；因容差跳过的字段计入 noop_skipped。
"""

from __future__ import annotations

from typing import Any, Protocol, Sequence

from .schema import DayRead, PriceLimitEventDetailRecord, PriceLimitEventRecord
from .sources.eastmoney import LimitPoolStock

DETAIL_FILL_FIELDS = (
    "seal_amount",
    "first_limit_time",
    "close_price",
    "stock_float_market_cap",
    "turnover_amount",
)
_DETAIL_FILL_FIELDS = DETAIL_FILL_FIELDS
_DETAIL_FILL_FIELD_SET = frozenset(DETAIL_FILL_FIELDS)

# 双方均有 seal_amount 时，相对东财值偏差超过该比例则告警（不失败）。
SEAL_AMOUNT_WARN_RATIO = 0.01
# force 覆盖用的极小相对阈：远小于告警 ±1%，仅过滤浮点噪声，不抬到 warn 口径。
FORCE_OVERWRITE_REL_EPS = 1e-9


def parse_force_fields(raw: str | None, *, force: bool) -> frozenset[str] | None:
    """解析 `--fields`。未 force 时返回 None；force 且未给 fields 时返回全部补缺字段。

    `--fields` 必须搭配 `--force`。字段名逗号分隔，只能是 DETAIL_FILL_FIELDS 成员。
    """
    if raw is not None and not force:
        raise ValueError("--fields 需要 --force")
    if not force:
        return None
    if raw is None:
        return frozenset(DETAIL_FILL_FIELDS)
    parts = [part.strip() for part in raw.split(",")]
    names = [part for part in parts if part]
    if not names:
        raise ValueError("--fields 不能为空；请给出补缺字段名，逗号分隔")
    unknown = sorted({name for name in names if name not in _DETAIL_FILL_FIELD_SET})
    if unknown:
        allowed = ", ".join(DETAIL_FILL_FIELDS)
        raise ValueError(f"--fields 含非法字段：{', '.join(unknown)}；允许：{allowed}")
    # 保序去重后的集合；顺序对覆盖逻辑无影响
    return frozenset(names)


class _DayReader(Protocol):
    def read_day(self, trade_date: str, previous_trade_date: str | None) -> DayRead: ...

    def list_price_limit_events(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[PriceLimitEventRecord]: ...


class _DetailSaver(Protocol):
    def save_price_limit_event_details(self, trade_date: str, details: list[dict[str, Any]]) -> None: ...


def list_enrich_trade_dates(repo: _DayReader) -> list[str]:
    """当前后端中已有涨跌停事件的全部交易日（升序）。"""
    events = repo.list_price_limit_events(start_date=None, end_date=None)
    return sorted({event.trade_date for event in events})


def _relative_diff(current: float, incoming: float) -> float:
    """相对东财（incoming）的绝对比例偏差。incoming 为 0 时退化为相对 current。"""
    if incoming == 0 and current == 0:
        return 0.0
    denom = abs(incoming) if incoming != 0 else abs(current)
    return abs(current - incoming) / denom


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _force_materially_differs(current: object, incoming: object) -> bool:
    """force 覆盖判定：数值用极小相对阈，其它类型仍用 !=。"""
    if _is_number(current) and _is_number(incoming):
        return _relative_diff(float(current), float(incoming)) > FORCE_OVERWRITE_REL_EPS
    return current != incoming


def _seal_amount_warning(
    *,
    identity: str,
    name: str,
    current: float | None,
    incoming: float | None,
    forced: bool,
) -> dict[str, Any] | None:
    if current is None or incoming is None:
        return None
    if not isinstance(current, (int, float)) or not isinstance(incoming, (int, float)):
        return None
    if isinstance(current, bool) or isinstance(incoming, bool):
        return None
    ratio = _relative_diff(float(current), float(incoming))
    if ratio <= SEAL_AMOUNT_WARN_RATIO:
        return None
    return {
        "identity": identity,
        "name": name,
        "ledger_seal_amount": float(current),
        "pool_seal_amount": float(incoming),
        "relative_diff": ratio,
        "forced": forced,
    }


def build_enrich_patches(
    events: list[PriceLimitEventRecord],
    details: list[PriceLimitEventDetailRecord],
    zt_pool: list[LimitPoolStock],
    zb_pool: list[LimitPoolStock],
    *,
    force: bool = False,
    force_fields: frozenset[str] | Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """生成补缺（或 force 覆盖）patch 与对账报告。不改账，写库由调用方决定。

    force_fields：仅当 force=True 时生效；为 None 时覆盖全部 DETAIL_FILL_FIELDS。
    缺字段补缺仍对全部补缺字段生效，不受 force_fields 限制。
    """
    if force:
        overwrite_fields = (
            frozenset(DETAIL_FILL_FIELDS)
            if force_fields is None
            else frozenset(force_fields)
        )
    else:
        overwrite_fields = frozenset()

    detail_by_id = {(d.market, d.code, d.direction): d for d in details}
    zt_by_code = {s.code: s for s in zt_pool}
    zb_by_code = {s.code: s for s in zb_pool}

    patches: list[dict[str, Any]] = []
    filled: dict[str, list[str]] = {}
    unmatched: list[dict[str, str]] = []
    streak_mismatch: list[dict[str, Any]] = []
    market_mismatch: list[dict[str, Any]] = []
    seal_amount_warnings: list[dict[str, Any]] = []
    noop_skipped = 0

    for event in events:
        if event.direction != "up":
            continue
        identity = f"{event.market} {event.code} {event.direction}"
        pool = zt_by_code if event.closed_at_limit else zb_by_code
        stock = pool.get(event.code)
        if stock is None:
            unmatched.append({"identity": identity, "name": event.name})
            continue
        if stock.market != event.market:
            market_mismatch.append({"identity": identity, "pool_market": stock.market})
            continue

        detail = detail_by_id.get((event.market, event.code, event.direction))
        patch: dict[str, Any] = {
            "market": event.market,
            "code": event.code,
            "direction": event.direction,
        }
        fields: list[str] = []
        seal_forced = False
        for field in DETAIL_FILL_FIELDS:
            current = getattr(detail, field) if detail is not None else None
            incoming = getattr(stock, field)
            if incoming is None:
                continue
            if current is None:
                patch[field] = incoming
                fields.append(field)
                continue
            if field not in overwrite_fields:
                continue
            if _force_materially_differs(current, incoming):
                patch[field] = incoming
                fields.append(field)
                if field == "seal_amount":
                    seal_forced = True
            elif current != incoming:
                # 仅数值浮点噪声：旧 != 会写 patch，现按容差跳过
                noop_skipped += 1

        warning = _seal_amount_warning(
            identity=identity,
            name=event.name,
            current=getattr(detail, "seal_amount") if detail is not None else None,
            incoming=stock.seal_amount,
            forced=seal_forced,
        )
        if warning is not None:
            seal_amount_warnings.append(warning)

        if fields:
            patches.append(patch)
            filled[identity] = fields

        if (
            event.direction == "up"
            and event.closed_at_limit
            and stock.streak_height is not None
            and stock.streak_height != event.streak_height
        ):
            streak_mismatch.append(
                {
                    "identity": identity,
                    "name": event.name,
                    "ledger_streak": event.streak_height,
                    "pool_streak": stock.streak_height,
                }
            )

    report = {
        "matched": len(filled),
        "unmatched": unmatched,
        "filled": filled,
        "streak_mismatch": streak_mismatch,
        "market_mismatch": market_mismatch,
        "force": force,
        "force_fields": sorted(overwrite_fields) if force else [],
        "seal_amount_warnings": seal_amount_warnings,
        "warning_count": len(seal_amount_warnings),
        "noop_skipped": noop_skipped,
    }
    return patches, report


def enrich_events(
    repo: _DayReader | Any,
    trade_date: str,
    *,
    zt_pool: list[LimitPoolStock],
    zb_pool: list[LimitPoolStock],
    dry_run: bool = False,
    force: bool = False,
    force_fields: frozenset[str] | Sequence[str] | None = None,
) -> dict[str, Any]:
    """读当日事件与明细，生成补缺/force patch，非 dry-run 时写库。返回 JSON 报告。"""
    day = repo.read_day(trade_date, None)
    patches, report = build_enrich_patches(
        day.events,
        day.details,
        zt_pool,
        zb_pool,
        force=force,
        force_fields=force_fields,
    )
    if patches and not dry_run:
        repo.save_price_limit_event_details(trade_date, patches)
    return {
        "trade_date": trade_date,
        "source": "eastmoney",
        "dry_run": dry_run,
        "force": force,
        "patch_count": len(patches),
        "written": bool(patches) and not dry_run,
        **report,
    }

