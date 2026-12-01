# Changelog

本文件按 **asharekit 套件版本** 记录变更。各 skill 目录下的 `CHANGELOG.md` 已冻结为历史档案，不再追加。

版本约定：只公布套件 semver（见根目录 `VERSION`）。skill 没有独立版本号；任一 skill 出现破坏性变更，只抬升本套件版本。

## 0.6.0

首个正式套件版本（接续 `0.6.0-alpha.*` 测试版）。本版起停止双轨「口径」号：安装、文档与 Release 只认 `asharekit-v0.6.0`。

### 版本与发布

- 根目录新增 `VERSION`（当前 `0.6.0`）作为套件版本单一真源
- skill 不再声明独立口径/文档版本；`SKILL.md` 不保留 skill 自有 `metadata.version`
- 各 skill 的 `CHANGELOG.md` 冻结归档；此后变更只写本文件

### daily-market-review

- 收盘涨停的 `sectors` 改由同花顺静态板块字典圈组求交后写回，不再写入东财行业标签 `hybk`
- 去掉「不足 4 只不成组」门槛：排除更大组后剩 1 只也单列
- 历史日期与只出结果不写库用 `classify-sectors`（含 `--dry-run`）；`enrich-events` 不再写 `sectors`
- 封单额、首次涨停时间、收盘价、个股流通市值、成交额仍由 `save-events` 用东财涨停/炸板股池补缺

### streak-picker

- **板块归类与复盘写入的 `sectors` 对齐**（[#30](https://github.com/shenjee/asharekit/pull/30)）：标签是圈组后的概念名（无概念时为同花顺二级行业），不是东财 `hybk`
- 归类单位改为板块组：同一批 2 只及以上股票成套出现的多个标签只占一个强势板块名额，名称按 Unicode 码位用顿号连接；只有 1 只股票带有的标签仍各算一个板块
- 一排 / 二排只在当日强势板块的首板、二板里选；排序按封锁强度五键，连板高度不作为排序键
- 过了三道门槛（收盘价严格 < 30 元、流通市值严格 < 100 亿、`limit_rate_bp = 1000`）的龙头优先占一排名额
- 短格式不写 `sh` / `sz`；股票行含封成比与封单额排名
