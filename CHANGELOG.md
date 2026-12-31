# Changelog

本文件按 **asharekit 套件版本** 记录变更。各 skill 目录下的 `CHANGELOG.md` 已冻结为历史档案，不再追加。

版本约定：只公布套件 semver（见根目录 `VERSION`）。skill 没有独立版本号；任一 skill 出现破坏性变更，只抬升本套件版本。

## 0.9.2

每次收盘后获取大盘数据时，上海、深圳、创业板 PE 与指数、上涨家数、下跌家数一样自动获取并写入（[#47](https://github.com/shenjee/asharekit/issues/47)）。纯采集时机文档变更：不新增字段，不改存储单位，不改 `save-review` 的 patch 语义，不改取数渠道，不回填已写入台账。全市场 PE 未改。无云端迁移。

### daily-market-review

- [#47](https://github.com/shenjee/asharekit/issues/47)：每次收盘后获取大盘数据时，`pe_sh`、`pe_sz`、`pe_cy` 不必等用户另行点名，按既有交易所静态市盈率渠道自动获取并写入。
- 整理、补齐或写入这三项时，同样按该节采集和保存。只查看已保存数据时不取数。
- 上海仍取上交所每日概况 `PRODUCT_CODE` 为 `17` 的 `AVG_PE_RATE`，请求带 `Referer: https://www.sse.com.cn/`，`TRADE_DATE` 须与目标交易日同一天。深圳仍取深交所盘后统计 `TABKEY=tab1` 中「股票平均市盈率」的 `brsz`。创业板仍单独请求 `TABKEY=tab4`，取「平均市盈率(倍)」的 `today`。
- 某一市场取不到，或返回日期与目标交易日不一致，该字段留空并列入未完成。不换源，不拿其他日期代替，不填 `0`。
- 中午成交额合计仍不列入自动承诺，package 不取这项数。全市场 PE（`pe_all`）仍按现行写法。
- 字段名、单位和 `save-review` patch 语义不变。已经写入台账的历史 PE 不回填、不改写。

### streak-picker

- 无变更

## 0.9.1

交易日历覆盖扩展到 2027 年。A 股休市日按沪深北交易所 2027 年休市安排写入；港股休市与半日市按港交所 2027 年假期表写入。无云端迁移。

### daily-market-review

- `assets/trading_calendar.json` 增加 2027 年 A 股工作日休市日；沪、深、北交所仍共用这一份日历
- 新增 `assets/hk_trading_calendar.json`，覆盖 2025–2027 年港股休市日与半日市；半日市仍判定为交易日
- `TradingCalendar` 在 `market=hk` 时读取港股日历；默认及 `sh` / `sz` / `bj` 仍走 A 股日历。复盘写入校验不改，仍只使用 A 股交易日
- 缺少年份继续抛出明确错误，不把未知年份当成休市

### streak-picker

- 无选股公式变更。交易日判断继续读取复盘 skill 的 A 股日历，现已包含 2027 年

## 0.9.0

上海、深圳、创业板 PE 改为记录交易所公布的静态市盈率（[#44](https://github.com/shenjee/asharekit/issues/44)）。纯口径文档变更：不新增字段，不改存储单位，不改 `save-review` 的 patch 语义，不改已回填台账。全市场 PE 的取数来源未改。无云端迁移。

### daily-market-review

- [#44](https://github.com/shenjee/asharekit/issues/44)：`pe_sh` 记录上交所每日概况返回的 `result` 数组里 `PRODUCT_CODE` 为 `17` 的那一行的 `AVG_PE_RATE`。请求必须带 `Referer: https://www.sse.com.cn/`；不带这个头时，连接会被直接断开，没有返回内容。`TRADE_DATE` 是 `YYYYMMDD`，把目标交易日去掉横线后再比较。上交所说明页只作定义说明，不是取数页。
- 三项取到的数值可能带千分位逗号。去掉逗号和首尾空格后再按数字记录，保留两位小数。
- `pe_sz`：深交所盘后统计返回 JSON 数组，取 `metadata.tabkey` 等于 `tab1` 的那一项；日期在 `metadata.subname`；在 `data` 里找 `zbmc` 等于「股票平均市盈率」的行，取 `brsz`。
- `pe_cy`：单独请求 `TABKEY=tab4`，取 `metadata.tabkey` 等于 `tab4` 的那一项；日期在 `metadata.subname`；在 `data` 里找 `indicator` 去掉首尾空格后等于「平均市盈率(倍)」的行，取 `today`。只请求 `tab1` 时创业板这一栏是空的。
- 这三项记为静态市盈率，直接记录交易所当日公布值，不由系统按个股计算，保留两位小数。某一市场取不到，或返回日期与目标交易日不一致，该字段留空并列入未完成。禁止用同花顺、指数 PE、上交所说明页代替。不再用指数代码 `000001`、`399001`、`399006` 取同花顺市盈率。
- 「PE 仍以证券软件展示为准」不再适用于上海、深圳、创业板 PE；成交额、市值仍按原口径。
- 核对样例 2026-12-28：上海 `15.71`、深圳 `23.71`、创业板 `32.39`。
- 全市场 PE（`pe_all`）仍按现行写法，本次不改取数来源。
- 字段名、单位和 `save-review` patch 语义不变。台账 2026-08-13 至 2026-12-24 已写入的静态市盈率不回填、不改写。

### streak-picker

- 无变更

## 0.8.0

台账新增可空原子字段「中午成交额合计」（[#41](https://github.com/shenjee/asharekit/issues/41)），并纳入中位数涨跌幅改为沪深个股自算（[#40](https://github.com/shenjee/asharekit/issues/40)）。同步键集变严：须先部署云端迁移 `0008`，再让新客户端读云端或向云端同步。`schema_version` 仍为 1。不回填历史台账和飞书，不改飞书表结构。

### daily-market-review

- [#40](https://github.com/shenjee/asharekit/issues/40)：中位数涨跌幅只按个股行情自算，统计市场范围是上海、深圳，不含北京市场（北交所）。去掉「优先直接记录证券软件展示的中位数」。上涨家数、下跌家数仍覆盖上海、深圳和北京，且仍只录软件展示值。回头波、北京成交额、北京融资余额的市场范围未改。package 不计算、也不过滤中位数。
- [#41](https://github.com/shenjee/asharekit/issues/41)：总体复盘增加可空字段 `noon_turnover_amount`（中午成交额合计），按元存储；`null` 表示未取得，不用 `0` 表示未取得。`save-review` 按现有 patch 语义处理；`get` 与同步上传、下载都带上该字段。不把它写入全天 `turnover_amount_total`。全天成交额四个字段和合计公式不变。
- 中午口径：上证指数 `sh000001` + 深证综指 `sz399106` + 北证50 `bj899050`，截至当日 11:30 的累计成交额。新浪 15 分钟与 5 分钟 K 线须核对一致。完整复盘或点名成交额时采集；取不到则留空并列入未完成。点名其他字段不扩大范围。package 不取这项数。
- 仍不处理盘中实时账本、开盘情绪或情绪周期阶段判断。收盘后的日度复盘可以保存截至 11:30 的中午成交额合计。
- 云端迁移 `0008_noon_turnover_amount.sql`：加可空列，并替换 `review_json`、`patch_review_fields`、`sync_review_keys`、`insert_sync_review`。已发布的 `0001`–`0007` 不改。SQLite 新库建表含该列；打开已有库时补列，旧行保持空值。
- 新客户端读取总体复盘要求云端 `review_json` 已含 `noon_turnover_amount`。未部署 `0008` 时，新客户端的 `get` 会因缺键失败。

### streak-picker

- 无变更

## 0.7.3

补注中位数涨跌幅自算样本口径（[#38](https://github.com/shenjee/asharekit/issues/38)）。纯口径/行为文档修正；package 仍不计算中位数，不 bump 主版本，不回填历史台账。

### daily-market-review

- 权威口径 §2.4：保留「直接记录证券软件展示的全市场中位数；未取得时留空」；若根据个股行情自算，样本须排除已退市、已摘牌、已合并的旧代码以及**停牌**股票（按上市状态或权威退市/摘牌/合并/停牌名单识别）
- 行为说明「市场宽度」核验行与上述自算排除规则对齐
- 上涨/下跌家数仍只录软件展示值；本切片不跟改家数自算规则

### streak-picker

- 无变更

## 0.7.2

跟进 `enrich-events --all` 大规模回溯的健壮性（[#36](https://github.com/shenjee/asharekit/issues/36)）。不改 `--force` / `--fields` / `--all` 契约，不 bump 主版本。

### daily-market-review

- `--all` 相邻交易日请求之间固定间隔约 **0.5s**，减轻东财限流
- 东财股池 HTTP 重试改为短指数退避（约 **0.5s → 1s → 2s**）
- force 覆盖对数值字段改用极小相对阈（约 **`1e-9`**），不再用裸 `!=`；告警仍为 **±1%**，与覆盖判定解耦
- 报告可选增加 **`noop_skipped`**：因浮点容差跳过覆盖的字段计数（单日与 `--all` 汇总均含）

### streak-picker

- 无变更

## 0.7.1

修复沪市涨停 `seal_amount` 历史脏数据无法自愈的问题（[#34](https://github.com/shenjee/asharekit/issues/34)）。现行东财 `fund → seal_amount` 映射保持不变。

### daily-market-review

- `enrich-events` 新增 opt-in `--force`（**默认关闭**）：开启后用东财股池值覆盖已有明细补缺字段；可用 `--fields`（逗号分隔）限定字段，省略则覆盖全部 5 个；`--fields` 必须搭配 `--force`；默认路径仍只补缺、不覆盖
- `enrich-events` 新增 `--all`：对**当前选用后端**中全部已有涨跌停事件的交易日做补缺/对账（与 `--date` 二选一）；不硬编码 SQLite 或 Supabase
- `seal_amount` 与东财值双方均有且相对偏差超过 **±1%** 时写入 `seal_amount_warnings`（`--dry-run` 与写库均可看到）；写库时仅告警、**不**因此失败；告警只针对 `seal_amount`
- `save-events` 落库后自动补缺仍默认不 force；报告中可含上述警告

### streak-picker

- 无选股公式变更。对本机/当前后端跑完 `enrich-events --all --force` 后，可对受影响交易日重跑 `pick` 做封成比排名 spot-check

## 0.7.0

破坏性口径变更（[#32](https://github.com/shenjee/asharekit/issues/32)）：事件 `sectors` 改记当日市场主叙事主题词，不再由同花顺字典圈组写回。

### daily-market-review

- `save-events` 不再自动圈组并写回 `sectors`；`classify-sectors` 改为只读查询同花顺字典圈组，永不落事件
- 事件 `sectors` 只允许写入收盘涨停主题词（主叙事在前的有序列表）；炸板、跌停禁止新写；`limit_up_reasons` 仍不替代所属板块（对齐并关闭 [#25](https://github.com/shenjee/asharekit/issues/25) 的旧分层）
- 主题词由 Agent 按 skill「当日板块内容」流程检索、交叉后经 `save-event-details` 写入；无自动找板块 CLI；存疑只写当次说明
- 同花顺行业/概念保留为独立板块表；新增 `assets/stock_boards.meta.json` 版本四元组（分类体系=同花顺，体系版本可空，版本号=1.0，生效日期=2026-11-16）
- 历史事件 `sectors` 不清空、不迁移、不重跑；主题词只从 0.7.0 启用后的新交易日写入（勿与字典生效日混淆）
- 云端迁移 `0007_sectors_theme_words.sql`：校验主题词只写收盘涨停；`replace_direction` **不**迁移 `sectors`（跌停/炸板残留不带入新收盘涨停）

### streak-picker

- 强势板块与名单展示只读事件主题词 `sectors`；不查询、不展示同花顺资格
- **不改** [#21](https://github.com/shenjee/asharekit/issues/21) 一排 / 二排选股门槛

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
