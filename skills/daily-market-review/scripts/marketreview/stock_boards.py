"""随包安装的同花顺个股板块字典（独立查询表，不写进涨停事件）。"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .errors import MarketReviewError

_HEADER = ("股票代码", "股票简称", "同花顺一级行业", "同花顺二级行业", "同花顺三级行业", "所属概念")
_META_REQUIRED = ("分类体系", "体系版本", "版本号", "生效日期")


def stock_boards_path() -> Path:
    return Path(__file__).resolve().parents[2] / "assets" / "stock_boards.csv"


def stock_boards_meta_path() -> Path:
    return Path(__file__).resolve().parents[2] / "assets" / "stock_boards.meta.json"


@dataclass(frozen=True)
class StockBoard:
    code: str
    name: str
    industry_l1: str
    industry_l2: str
    industry_l3: str
    concepts: tuple[str, ...]


@dataclass(frozen=True)
class StockBoardVersion:
    """板块表版本四元组；记在字典快照上，不在每只股票行上重复。"""

    taxonomy: str
    taxonomy_version: str | None
    version: str
    effective_date: str


def concept_tokens(text: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in text.split("、") if part.strip())


@lru_cache(maxsize=1)
def load_stock_boards_version() -> StockBoardVersion:
    path = stock_boards_meta_path()
    if not path.is_file():
        raise MarketReviewError(
            code="SECTOR_DICTIONARY_MISSING",
            message=f"个股板块字典版本元数据不存在：{path}",
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise MarketReviewError(
            code="SECTOR_DICTIONARY_MISSING",
            message=f"个股板块字典版本元数据不是合法 JSON：{path}",
        ) from exc
    if not isinstance(payload, dict):
        raise MarketReviewError(
            code="SECTOR_DICTIONARY_MISSING",
            message="个股板块字典版本元数据必须是对象",
        )
    missing = [key for key in _META_REQUIRED if key not in payload]
    if missing:
        raise MarketReviewError(
            code="SECTOR_DICTIONARY_MISSING",
            message=f"个股板块字典版本元数据缺少字段：{', '.join(missing)}",
        )
    taxonomy = payload["分类体系"]
    taxonomy_version = payload["体系版本"]
    version = payload["版本号"]
    effective_date = payload["生效日期"]
    if type(taxonomy) is not str or not taxonomy.strip():
        raise MarketReviewError(
            code="SECTOR_DICTIONARY_MISSING",
            message="分类体系必须为非空字符串",
        )
    if taxonomy_version is not None and type(taxonomy_version) is not str:
        raise MarketReviewError(
            code="SECTOR_DICTIONARY_MISSING",
            message="体系版本必须为字符串或 null",
        )
    if type(version) is not str or not version.strip():
        raise MarketReviewError(
            code="SECTOR_DICTIONARY_MISSING",
            message="版本号必须为非空字符串",
        )
    if type(effective_date) is not str or not effective_date.strip():
        raise MarketReviewError(
            code="SECTOR_DICTIONARY_MISSING",
            message="生效日期必须为非空字符串",
        )
    return StockBoardVersion(
        taxonomy=taxonomy.strip(),
        taxonomy_version=None if taxonomy_version is None else taxonomy_version.strip() or None,
        version=version.strip(),
        effective_date=effective_date.strip(),
    )


def stock_board_version_as_dict(version: StockBoardVersion | None = None) -> dict[str, str | None]:
    item = version or load_stock_boards_version()
    return {
        "分类体系": item.taxonomy,
        "体系版本": item.taxonomy_version,
        "版本号": item.version,
        "生效日期": item.effective_date,
    }


@lru_cache(maxsize=1)
def load_stock_boards() -> dict[str, StockBoard]:
    """按 `600000.SH` 这种代码索引。文件随 skill 安装；查询行业/概念资格时用，不写事件 `sectors`。"""
    # 版本元数据与字典成套；缺任一件都不能当完整板块表用。
    load_stock_boards_version()
    path = stock_boards_path()
    if not path.is_file():
        raise MarketReviewError(
            code="SECTOR_DICTIONARY_MISSING",
            message=f"个股板块字典不存在：{path}",
        )
    boards: dict[str, StockBoard] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != _HEADER:
            raise MarketReviewError(
                code="SECTOR_DICTIONARY_MISSING",
                message="个股板块字典表头与 #22 不一致",
            )
        for row in reader:
            board = StockBoard(
                code=row["股票代码"],
                name=row["股票简称"],
                industry_l1=row["同花顺一级行业"],
                industry_l2=row["同花顺二级行业"],
                industry_l3=row["同花顺三级行业"],
                concepts=concept_tokens(row["所属概念"]),
            )
            boards[board.code] = board
    return boards
