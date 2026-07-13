# 有道云笔记导出工具

这是一个可移植的 Hermes skill + 脚本包，用于将有道云笔记导出为本地文件、元数据、执行账本、进度记录和审计报告。

本包的边界是：**有道云笔记 → 本地导出产物**。它本身不会写入 gbrain 或任何下游知识库。

> 当前发布定位：`v0.1.0-rc / experimental`。该流程来自真实有道云笔记导出/旧 `.note` 升级实践，并在受控 fixtures 上做过回归验证；但不承诺覆盖所有账号、所有笔记形态和所有第三方通知平台。

## 能做什么

- 只读盘点有道云笔记，不读取正文、不修改云端状态。
- 通过已验证的 `youdaonote` CLI 读取普通笔记。
- 通过可见 Playwright 浏览器流程升级旧版普通 `.note` 笔记。
- 正确处理“可读但内容为空”的笔记。
- 对敏感、附件、媒体、源损坏等类型做分类。
- 旧版笔记升级后，对账 old/new fileId。
- 只在验证后，把旧原件/重复副本删除到有道回收站。
- 在安全时清理转换后的 `X(1).note` 等后缀。
- 按固定 group 执行，保留持久账本、`progress.json`、stdout heartbeat、可恢复执行和最终 audit。

## 依赖模型

这个 skill 适合 AI agent 或操作者安装和验证，但它 **不会自动安装依赖**。

脚本只提供检查、模板和执行逻辑。调用方/操作者必须在用户明确同意后，显式安装和配置运行依赖。

runner/checker 不会静默执行以下行为：

- 安装 Python 包；
- 安装浏览器二进制；
- 安装 CLI；
- 修改 shell 启动文件；
- 自动登录有道；
- 打印凭据、cookie、token 或敏感笔记正文。

## 运行要求

必需能力：

- Python 3.9+；
- 在选定 Python 解释器里安装 Playwright；
- 为同一个解释器安装 Playwright Chromium；
- 已配置可用的 `youdaonote` CLI；
- 能访问有道云笔记网络；
- 可写本地输出目录；
- 如果需要升级旧 `.note`：需要一个已经登录有道的可见持久浏览器 profile。

配置优先级：

```text
默认值 < 本地配置文件 < YOUDAO_EXPORT_* 环境变量
```

常用环境变量：

| 设置 | config key | 环境变量 | 默认值 |
| --- | --- | --- | --- |
| runner/浏览器自动化 Python | `python_bin` | `YOUDAO_EXPORT_PYTHON_BIN` | `python3` |
| 有道 CLI 命令/路径 | `cli_path` | `YOUDAO_EXPORT_CLI` | `youdaonote` |
| 本地运行输出根目录 | `output_root` | `YOUDAO_EXPORT_OUTPUT_ROOT` | `~/.youdao-notes-export/runs` |
| 持久浏览器 profile | `browser_profile_dir` | `YOUDAO_EXPORT_BROWSER_PROFILE_DIR` | `~/.youdao-notes-export/browser-profile` |
| group 大小 | `batch_size` | `YOUDAO_EXPORT_BATCH_SIZE` | `10` |
| inventory 重试次数 | `inventory_max_attempts` | `YOUDAO_EXPORT_INVENTORY_MAX_ATTEMPTS` | `3` |
| inventory 重试间隔 | `inventory_retry_delay_seconds` | `YOUDAO_EXPORT_INVENTORY_RETRY_DELAY_SECONDS` | `30` |
| inventory heartbeat 间隔 | `inventory_heartbeat_seconds` | `YOUDAO_EXPORT_INVENTORY_HEARTBEAT_SECONDS` | `600` |
| host 投递命令 | `delivery_command` | `YOUDAO_EXPORT_DELIVERY_COMMAND` / `AGENT_DELIVERY_COMMAND` / `HERMES_DELIVERY_COMMAND` | 未设置 |
| 是否要求投递 sink | `delivery_required` | `YOUDAO_EXPORT_DELIVERY_REQUIRED` / `AGENT_DELIVERY_REQUIRED` / `HERMES_DELIVERY_REQUIRED` | `false` |

## 安装依赖

选择一个 Python 解释器，并始终把它作为 `python_bin` / `YOUDAO_EXPORT_PYTHON_BIN` 使用。

### 1. 安装 Python 3.9+

macOS + Homebrew：

```bash
brew install python
python3 --version
```

Ubuntu/Debian/WSL：

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-venv
python3 --version
```

如果使用虚拟环境：

```bash
python3 -m venv .venv
. .venv/bin/activate
python --version
```

然后把 `python_bin` 设置为该解释器，例如 `python`、`.venv/bin/python` 或绝对路径。

### 2. 在同一个 Python 中安装 Playwright 和 Chromium

```bash
<python_bin> -m pip install playwright
<python_bin> -m playwright install chromium
```

示例：

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
```

### 3. 安装并配置 `youdaonote` CLI

请根据 `youdaonote` CLI 的官方/项目说明安装。README 不猜测安装命令，因为 CLI 来源必须由操作者确认。

安装后确保满足以下任一条件：

- `youdaonote` 在 `PATH` 中；
- `export_config.yaml` 中的 `cli_path` 指向安装路径；
- 当前运行设置了 `YOUDAO_EXPORT_CLI=/absolute/path/to/youdaonote`。

验证：

```bash
youdaonote check
```

不要在日志里打印 CLI 配置、认证 token、cookie 或凭据。

## 配置

复制模板。把本机配置放在 skill/source package 外面：

```bash
mkdir -p ~/.config/youdao-notes-export
cp templates/export_config.example.yaml ~/.config/youdao-notes-export/export_config.yaml
export YOUDAO_EXPORT_CONFIG="$HOME/.config/youdao-notes-export/export_config.yaml"
```

最小配置示例：

```yaml
python_bin: python3
cli_path: youdaonote
output_root: ~/.youdao-notes-export/runs
browser_profile_dir: ~/.youdao-notes-export/browser-profile
batch_size: 10
allow_cloud_mutation: false
inventory_max_attempts: 3
inventory_retry_delay_seconds: 30
inventory_heartbeat_seconds: 600
```

临时环境变量覆盖示例：

```bash
export YOUDAO_EXPORT_PYTHON_BIN=python3
export YOUDAO_EXPORT_CLI=/path/to/youdaonote
export YOUDAO_EXPORT_OUTPUT_ROOT="$HOME/.youdao-notes-export/runs"
export YOUDAO_EXPORT_BROWSER_PROFILE_DIR="$HOME/.youdao-notes-export/browser-profile"
export YOUDAO_EXPORT_BATCH_SIZE=10
```

## 环境检查

先运行 checker：

```bash
python3 scripts/check_env.py --config "$YOUDAO_EXPORT_CONFIG"
```

它只输出 JSON 状态和提示，不安装任何东西。

预期成功形态：

```json
{
  "dependency_model": "check_only_no_auto_install",
  "ok": true
}
```

runner 健康检查：

```bash
python3 scripts/youdao_export_all.py health --config "$YOUDAO_EXPORT_CONFIG" --dry-run
python3 scripts/youdao_export_all.py health --config "$YOUDAO_EXPORT_CONFIG"
python3 scripts/verify_supervisor_contract.py
```

`--dry-run` 不启动 Playwright 浏览器；非 dry-run 会验证所配置 Python 中 Playwright 可导入且 Chromium 可启动。

## 浏览器登录

旧 `.note` 升级使用可见 Playwright 持久 profile。用户需要先登录一次：

```bash
python3 scripts/youdao_export_all.py browser-login --config "$YOUDAO_EXPORT_CONFIG"
```

脚本会打开浏览器窗口，用户扫码/完成有道登录。profile 保存在 `browser_profile_dir`，后续运行复用。

如果后续运行进入登录页，runner 会把整个 mutation 阶段暂停为 `browser_login_required`，而不是让每个 item 都失败。

## 基本流程

只读盘点和计划：

```bash
python3 scripts/youdao_export_all.py inventory --config "$YOUDAO_EXPORT_CONFIG" --run-id <run_id>
python3 scripts/youdao_export_all.py plan-groups --config "$YOUDAO_EXPORT_CONFIG" --run-dir ~/.youdao-notes-export/runs/<run_id> --batch-size 10
```

长时间 `run-groups` 必须通过 heartbeat consumer wrapper 或等价 supervisor 执行。除非 host agent 自己实现了 stdout/progress 消费和真实用户可见投递，否则不要直接运行长任务。

只读模式优先：

```bash
python3 scripts/agent_heartbeat_consumer_example.py \
  --sink-command '<host-agent-deliver-command>' \
  --delivery-log ~/.youdao-notes-export/runs/<run_id>/agent_delivery_log.jsonl \
  -- \
  python3 scripts/youdao_export_all.py run-groups \
    --config "$YOUDAO_EXPORT_CONFIG" \
    --run-dir ~/.youdao-notes-export/runs/<run_id>
```

云端修改必须经过用户明确同意：

```bash
python3 scripts/agent_heartbeat_consumer_example.py \
  --sink-command '<host-agent-deliver-command>' \
  --delivery-log ~/.youdao-notes-export/runs/<run_id>/agent_delivery_log.jsonl \
  -- \
  python3 scripts/youdao_export_all.py run-groups \
    --config "$YOUDAO_EXPORT_CONFIG" \
    --run-dir ~/.youdao-notes-export/runs/<run_id> \
    --allow-cloud-mutation
```

清理和审计：

```bash
python3 scripts/youdao_export_all.py cleanup-renames --config "$YOUDAO_EXPORT_CONFIG" --run-dir ~/.youdao-notes-export/runs/<run_id> --allow-cloud-mutation
python3 scripts/youdao_export_all.py audit --config "$YOUDAO_EXPORT_CONFIG" --run-dir ~/.youdao-notes-export/runs/<run_id>
```

默认不允许云端修改；必须显式传入 `--allow-cloud-mutation`。

## AI Agent 使用指南

AI agent 安装/使用此 skill 时，应按以下顺序执行：

1. 阅读 `SKILL.md`、本 README、`templates/export_config.example.yaml` 和相关脚本。
2. 向用户说明依赖模型：skill 只检查依赖，不自动安装。
3. 任何安装或持久配置变更前，必须获得用户确认，并说明：
   - 改什么；
   - 为什么；
   - 范围；
   - 风险和影响；
   - 回滚/卸载方式；
   - 验证命令。
4. 不要臆造 `youdaonote` CLI 的安装来源；未知时询问用户/操作者。
5. 不要打印凭据、cookie、token 文件、CLI 配置内容或笔记正文。
6. 长任务必须使用 `scripts/agent_heartbeat_consumer_example.py` 或 host agent 自己实现的等价 consumer，并记录：`run_dir`、进程/session id、日志路径、`progress.json`、`agent_delivery_log.jsonl`，同时把紧凑进度同步给用户。

## Host 通知接入机制

这是本包最重要的 agent-visible progress contract。

本 skill 是 channel-neutral 的：它不知道如何发送微信、Telegram、Slack、Discord、邮件或其他平台消息。host AI agent 必须提供一个投递命令：

```bash
# 命令从 stdin 接收一条紧凑进度摘要。
# 只有用户可见消息被 host 通道接受/发送后才 exit 0。
# 失败时 exit 非 0，并向 stderr 写简短错误。
agent-deliver-current-user < stdin
```

supervisor 按顺序发现投递命令：

1. `--sink-command <command>`
2. `YOUDAO_EXPORT_DELIVERY_COMMAND`
3. `AGENT_DELIVERY_COMMAND`
4. `HERMES_DELIVERY_COMMAND`
5. config 中的 `delivery_command:`

通知敏感的长任务前，先做 preflight：

```bash
python3 scripts/agent_heartbeat_consumer_example.py \
  --config "$YOUDAO_EXPORT_CONFIG" \
  --check-delivery
```

如果测试声称“用户可见通知已验证”，必须 fail closed：

```bash
python3 scripts/agent_heartbeat_consumer_example.py \
  --config "$YOUDAO_EXPORT_CONFIG" \
  --delivery-required \
  --check-delivery
```

配置/env 示例：

```yaml
delivery_command: my-agent-deliver-current-user
delivery_required: true
```

```bash
export AGENT_DELIVERY_COMMAND='my-agent-deliver-current-user'
export AGENT_DELIVERY_REQUIRED=true
```

### 每组一条通知规则

对于长时间 `run-groups`，每个 `group-complete` 事件都必须触发一次投递尝试。不要静默把多个完成 group 合并成一条用户可见进度。

如果 host 通道有限流，host sink 应该做 pacing/retry/backoff，但仍保留“一组一次投递尝试”的语义，并把失败写入 `agent_delivery_log.jsonl`。

本地或 CI 契约测试可以使用 `scripts/local_outbox_delivery_sink.py` 作为假 host sink：

```bash
export AGENT_DELIVERY_COMMAND="python3 scripts/local_outbox_delivery_sink.py --outbox /tmp/youdao_delivery_outbox.jsonl"
python3 scripts/agent_heartbeat_consumer_example.py \
  --delivery-log ~/.youdao-notes-export/runs/<run_id>/agent_delivery_log.jsonl \
  -- \
  python3 scripts/youdao_export_all.py run-groups \
    --config "$YOUDAO_EXPORT_CONFIG" \
    --run-dir ~/.youdao-notes-export/runs/<run_id>
```

这只能证明 supervisor 能调用 sink 并记录 `delivered=true`，不能证明真实用户可见通道收到了消息。

推荐 host-agent 流程：

```bash
export AGENT_DELIVERY_COMMAND="agent-deliver-current-user"
python3 scripts/agent_heartbeat_consumer_example.py --check-delivery --delivery-required
python3 scripts/agent_heartbeat_consumer_example.py \
  --delivery-required \
  --delivery-log ~/.youdao-notes-export/runs/<run_id>/agent_delivery_log.jsonl \
  -- \
  python3 scripts/youdao_export_all.py run-groups --run-dir ~/.youdao-notes-export/runs/<run_id> --allow-cloud-mutation
```

后台/脱离 stdout 的任务，使用 polling 模式：

```bash
python3 scripts/agent_heartbeat_consumer_example.py \
  --poll-progress ~/.youdao-notes-export/runs/<run_id>/progress.json \
  --poll-interval 30 \
  --delivery-required \
  --delivery-log ~/.youdao-notes-export/runs/<run_id>/agent_delivery_log.jsonl
```

`agent_delivery_log.jsonl` 语义：

- `delivered=true`：host sink 已接受/发送用户可见消息；
- `delivered=false`：只是 stdout/log 观察，或 host 投递失败；
- 失败必须记录错误和 fallback。

stdout/log heartbeat 是必要信号，但不能单独算“用户收到通知”。

修改 supervisor/delivery 行为后必须运行：

```bash
python3 scripts/verify_supervisor_contract.py
```

该探针只在 `/tmp` 下创建临时文件，不访问有道云笔记；它会验证前台子进程 stdout 消费、`progress.json` 轮询、stdout-only `delivered=false`、sink 成功/失败记录、env/config sink 发现、`--check-delivery` 和 delivery-required fail-closed 行为。

## 输出目录

一次 run 写入 `~/.youdao-notes-export/runs/<run_id>/`：

```text
~/.youdao-notes-export/runs/<run_id>/
  inventory.jsonl
  inventory_attempts.jsonl
  groups/group_001.json
  group_results/group_001.results.jsonl
  group_summaries/group_001.summary.json
  failures/
  actions/
  progress.json
  final_audit.json
```

不要直接发布或分享本地 `runs/` 目录。它们可能包含 fileId、本地路径、截图、元数据和私有运行上下文。

## 安全原则

- 默认只读。
- 任何云端修改都必须显式传入 `--allow-cloud-mutation`。
- 永远不要清空有道回收站。
- 删除/重命名必须先验证。
- 不打印凭据或敏感正文。
- 登录失效、全局服务异常、重试耗尽、未知 mutation 状态时暂停。
- 普通 item 级失败应写入 failure/manual-review ledgers 后继续。
- 本地 config、browser profile、ledger、截图和 run 输出都视为私有运行产物。

## 发布卫生

发布包应只包含源码、文档和模板，例如：

```text
SKILL.md
README.md
README.zh-CN.md
scripts/
templates/
references/
LICENSE
.gitignore
RELEASE_NOTES.md
```

必须排除：

```text
runs/
**/__pycache__/
*.pyc
*.bak*
config.resolved.*
*.log
screenshots/
.browser-profile/
```
