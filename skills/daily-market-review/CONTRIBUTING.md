# 开发指南

本文档面向参与 `daily-market-review` 开发和调试的贡献者，不是最终用户安装说明。

本 skill 在 asharekit 源码仓库中的路径是 `skills/daily-market-review/`。

Agent 加载的 skill 只来自 GitHub Release 的版本包。开发时不要把源码目录软链接或复制到 Agent 的 skill 目录。改完代码并发布之后，再单独安装新的版本包。

开发前请阅读：

- [PRD](docs/PRD.md)
- [数据库设计](docs/数据库设计.md)
- `references/数据字段与口径.md`
- `references/资本市场复盘指标说明与统计口径.md`

[Supabase 云端后端设计](docs/Supabase云端后端设计.md) 是已选定的云端存储方向；目标包括两机本地上传合并、云端全量下载、默认 Supabase 与显式 SQLite。日常默认已是 Supabase（`CLOUD_DEFAULT_ENABLED=True`）。本机 `supabase.config` 的 `backend` 仍优先于该默认值。本机云端配置模板见 `config/*.example`，填写说明见 README「云端配置模板」与设计文档第 4 节；不要把填好的凭证提交进仓库。


## 获取源码

```bash
git clone https://github.com/shenjee/asharekit.git
cd asharekit
```

克隆下来的目录只用于开发和打包。它和 Agent 的 skill 目录没有关联。

## CLI 调试

以下命令在 `skills/daily-market-review/` 下执行。`--db` 必须放在子命令之前，并且不能单独把后端改成 SQLite。调试本地库时同时写上 `--backend sqlite`，并用临时文件，避免改到真实用户数据：

```bash
python3 scripts/cli.py --backend sqlite --db /tmp/marketreview-test.sqlite3 get --date 2026-08-21

python3 scripts/cli.py --backend sqlite --db /tmp/marketreview-test.sqlite3 save-review --date 2026-08-21 --input - <<'EOF'
{"pe_sh": 17.0, "advancing_count": 3210}
EOF

python3 scripts/cli.py --backend sqlite --db /tmp/marketreview-test.sqlite3 save-events --date 2026-08-21 --input - <<'EOF'
{"events": [{"market": "sh", "code": "600519", "name": "贵州茅台", "direction": "up", "closed_at_limit": true, "limit_rate_bp": 1000, "streak_height": 4}]}
EOF

python3 scripts/cli.py --backend sqlite --db /tmp/marketreview-test.sqlite3 save-event-details --date 2026-08-21 --input - <<'EOF'
{"details": [{"market": "sh", "code": "600519", "direction": "up", "sectors": ["白酒"], "limit_up_reasons": ["业绩增长"], "is_leader": true}]}
EOF
```

只写 `--db`、不写 `--backend sqlite` 时，当前默认后端是 Supabase，命令会以 `BACKEND_CONFLICT` 停止。

## 测试

在仓库根目录执行：

```bash
python3 -m unittest discover -s skills/daily-market-review/tests -p 'test_*.py'
python3 -m unittest discover -s skills/streak-picker/tests -p 'test_*.py'
```

GitHub Actions（仓库根目录 `.github/workflows/tests.yml`）按同样顺序跑这两条命令。复盘测试用到的隔离 PostgreSQL 由流水线自建，用 trust 本机连接，不读取 Secret、数据库密码或 `~/.marketreview`。

## 版本约定

只公布 asharekit 套件版本。根目录 `VERSION` 是单一真源，与 tag / `asharekit-vX.Y.Z.zip` 对齐；变更记在根 `CHANGELOG.md`。各 skill 无独立版本号，也不再追加各自的 `CHANGELOG.md`（已冻结为历史档案）。任一 skill 出现破坏性变更，只抬升套件 semver。

## 发布包内容

asharekit 整包发布。发布单位是套件，最终用户版本包命名为 `asharekit-vX.Y.Z.zip`，解压后得到并排的 skill 目录，一起放入 Agent 的 skill 目录。

`daily-market-review/` 应只包含运行所需内容：

```text
daily-market-review/
├── SKILL.md
├── README.md
├── LICENSE
├── config/
│   ├── supabase.config.example
│   └── supabase.secret.example
├── contracts/
│   └── supabase_rpc_v1.json
├── sql/
│   └── migrations/
├── scripts/
├── assets/
└── references/
```

`config/` 只放未填写的示例模板，供用户复制到 `~/.marketreview/` 后自行填写。`contracts/` 与 `sql/migrations/` 是备份 / 恢复 / 核验工具的运行依赖（函数合同与迁移副本），必须打进版本包。不要把 `.git/`、`tests/`、`__pycache__/`、本地数据库、已填写的凭证、编辑器配置或其他开发产物放入版本包。

`streak-picker/` 应只包含运行所需内容：

```text
streak-picker/
├── SKILL.md
├── README.md
├── LICENSE
└── scripts/
    ├── cli.py
    └── streakpicker/
```

各 skill 的 `README.md` 只说明安装和日常使用，不链接源码仓库，也不链接 `CONTRIBUTING.md`。`CONTRIBUTING.md`、`CHANGELOG.md` 和开发文档不打进版本包。

## 发布检查清单

正式发布前：

1. 确认根目录 `VERSION` 与根 `CHANGELOG.md` 已更新，且与拟发布的 tag / zip 名一致。
2. 运行两个 skill 的全部单元测试。
3. 确认或更新 `assets/trading_calendar.json` 与 `assets/hk_trading_calendar.json` 的覆盖范围。
4. 确认运行时说明文件不含开发文档目录字面量（由 `tests/test_runtime_docs.py` 覆盖；也可手动扫描 `SKILL.md`、`README.md` 和 `references/`）。
5. 按上述目录结构生成 `asharekit-vX.Y.Z.zip`，含全部 skill 目录。
6. 创建 GitHub Release，上传套件版本包（不要依赖 GitHub 自动生成的 Source code 压缩包）。
7. 用解压后的 ZIP 独立安装测试一次，确认各 skill 不依赖仓库中的额外文件（如 `tests/`）；确认 `daily-market-review/scripts/pg_backup.py` 在默认路径下能读到包内 `contracts/` 与 `sql/migrations/`（可用 `--help` / 合同文件存在性检查，不必连真实云端）；确认 `streak-picker` 能通过同级目录调用 `../daily-market-review/scripts/cli.py`。v0.3.4 发布包没有云端运行文件，不能当作当前交付包。验收不要求逐台交安装清单。
