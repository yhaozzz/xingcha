# 星槎 · Xingcha

[中文](README.md) · [English](README.en.md)

星槎，出自晋代《博物志》：有人乘槎而去，直抵天河。取意「驶向星河的船」——
一个独立运行的通用 agent，能力覆盖 Claude Code 的核心部分：读写文件、执行命令、
搜索代码、抓取网页、维护待办、派发子代理、自动压缩上下文、保存/恢复会话。

它不依赖 Claude Code，直接使用 **Anthropic Messages 协议** 调用模型。
默认配置指向 DeepSeek 官方兼容端点 `https://api.deepseek.com/anthropic`，
模型 `deepseek-flash` —— 与本机 Claude Code 使用的是同一接口。
换成任何 Anthropic 兼容端点（官方 API、代理、网关）只需改 `config.toml`。

## 实测对比

![星槎 vs Claude Code：五任务实测](docs/five-task-comparison.png)

同一 `deepseek-flash`、5 个确定性小任务、双方自动放行：

- 完成度：**5/5 vs 5/5**
- prompt token 合计：**106,806 vs 427,697（≈4.0×）**
- 轮数：**32 vs 36**；输出 token 基本持平（5,061 vs 4,972）

优势是固定上下文更轻、长会话成本更低、前缀缓存友好；在这批小任务上完成度和轮数不输。
fixture 很小，不代表大型仓库；详见 [五任务实测](docs/five-task-comparison.md)。

## 快速开始

```powershell
git clone https://github.com/yhaozzz/xingcha.git
cd xingcha

# 仓库不含密钥：复制示例配置，填入你自己的 API Key
Copy-Item config.example.toml config.toml

uv sync

# 交互式（显示「星槎」的中文大号字符画）
uv run xingcha

# 一次执行
uv run xingcha "统计 src 目录下有多少个 py 文件，并输出最大的三个"

# 自动放行所有操作（无人值守/批处理时用）
uv run xingcha --yes "把 README 里的 TODO 段落改成英文"

# 恢复最近的会话
uv run xingcha --resume

# 全屏 TUI（需先 uv sync --extra tui）
uv run xingcha --tui
# TUI 内：/exit /clear /trace；ctrl+↑ / ctrl+↓ 跳到上/下一个提问
```

启动字符画只在交互式终端显示：中文「星槎」使用内置的半块字符画（宋体渲染，
薰衣草→冰蓝→薄荷渐变），按终端宽度自动选用大/小两版，不需要额外字体或图形库；
换成其他文字则回退到 figlet 英文字体。开关和字体在 `[ui]` 里配置。

## 配置

`config.toml` 不在仓库中（已被 `.gitignore` 忽略）。先复制示例并填入你的密钥：

```powershell
Copy-Item config.example.toml config.toml
```

配置文件按层合并（后者覆盖前者）：`~/.xingcha/config.toml` → `./config.toml` → `./xingcha.toml`。
再用 `--profile fast`（或 `XINGCHA_PROFILE`、`[agent] profile`）叠加命名 profile。
`xingcha --dump-config` 输出最终配置（密钥打码）。

配置项：

```toml
[provider]
base_url  = "https://api.deepseek.com/anthropic"
api_key   = "sk-..."
model     = "deepseek-flash"
max_tokens = 8192
# protocol = "anthropic"   # anthropic | openai（OpenAI 兼容 Chat Completions）

[permissions]
mode = "ask"   # ask | auto | deny

[shell]
program = "auto"   # auto | powershell | bash
timeout = 120

[ui]
banner = true      # 启动时是否显示大字
text   = "星槎"    # 中文大字使用内置字符画；换成其他文字回退到 figlet
font   = "slant"   # figlet 回退字体：slant / big / standard / small / ansi_shadow / script / doom
```

用 OpenAI 兼容端点时设 `protocol = "openai"`，`base_url` 通常要填到 `/v1`
（如 `https://api.deepseek.com/v1`）。MCP 服务器在 `[mcp.servers.<name>]` 配置（stdio），
工具以 `mcp__<server>__<tool>` 暴露；完整示例见 `config.example.toml`。

优先级：命令行参数 > 环境变量 > profile > 配置层 > 默认值。
环境变量：`XINGCHA_BASE_URL` / `XINGCHA_API_KEY` / `XINGCHA_MODEL` / `XINGCHA_PROFILE`
（旧的 `ASTRA_*` / `MYAGENT_*` 名字仍兼容），也接受
`ANTHROPIC_BASE_URL` / `ANTHROPIC_AUTH_TOKEN` / `ANTHROPIC_MODEL`。

> `base_url` 必须包含 `/anthropic` 后缀（DeepSeek 兼容层的路径规则）。
> 遇到 401 时检查 `api_key`；遇到 404 时检查 `base_url` 是否完整。

## 命令行

```
xingcha [任务...]                    交互式或单次执行
  -c, --config PATH                指定配置文件
  -m, --model NAME                 覆盖模型名
      --base-url URL               覆盖接口地址
      --protocol anthropic|openai  覆盖 API 协议
      --permission ask|auto|deny|plan  覆盖权限模式
      --profile NAME               选择配置 profile
      --dump-config                打印最终配置（密钥打码）后退出
      --yes                        等价于 --permission auto
      --resume [SESSION_ID]        恢复会话（默认最近一个）
      --fork [SESSION_ID]          复制会话前缀开新会话（默认最近一个）
      --show-trace [SESSION_ID]    打印会话轨迹后退出
      --tui                        全屏 Textual 界面（需 tui extra）
      --cwd DIR                    指定工作目录
      --no-color                   关闭彩色输出
```

交互模式命令：`/help`、`/exit`、`/clear`、`/compact`、`/trace`、`/todos`。

## 工具

| 工具 | 作用 | 是否需要确认 |
|---|---|---|
| `read_file` | 按行读取文件（带行号） | 否 |
| `write_file` | 写入/覆盖整个文件 | 是 |
| `edit_file` | 精确字符串替换（改局部代码） | 是 |
| `list_dir` | 列目录 | 否 |
| `glob` | 按通配符找文件，如 `**/*.py` | 否 |
| `grep` | 正则搜索文件内容 | 否 |
| `bash` | 执行 shell 命令（Windows 下默认 PowerShell） | 是 |
| `web_fetch` | 抓取网页并转成可读文本 | 否 |
| `todo_write` | 维护任务清单 | 否 |
| `task` | 派发子代理执行独立子任务 | 否（子代理内部操作仍受权限控制） |
| `workflow` | 按顺序运行多步子代理计划，返回各步报告 | 否（内部操作仍受权限控制） |
| `board` | 共享任务板，协调子代理（add / list / update） | 否 |
| `skill` | 按名称加载项目 skill（Markdown 指令） | 否 |

`bash` 对明显危险的操作（`rm -rf /`、格式化磁盘、关机等）做硬拦截，任何模式下都拒绝。

## 权限模型

- 默认 `ask`：写文件、改文件、执行命令前弹出 `y/n/a`（a = 本次会话内该工具全部放行）。
- `auto`：不再询问，适合 `--yes` 批处理。
- `deny`：只读模式，拒绝一切写操作和命令。
- `plan`：只读模式，适合先让 agent 出方案；写操作和命令都会被拒绝。
- 规则：`allow` / `deny` 列表，如 `"bash:git status*"`、`"write_file:*.env"`；
  deny 优先，`--yes` 也拦得住。
- `workspace`：约束 `path` / `cwd` 参数在目录内（对 shell 命令文本不是强制沙箱）。
- 非交互终端（如脚本管道）下，需要确认的操作默认拒绝，除非显式 `--yes`。

## 项目指令与 skills

- 启动时自动读取工作目录及上级的 `XINGCHA.md` / `AGENTS.md`，追加到系统提示词（最多 32KB）。
- `~/.xingcha/skills/` 与 `<项目>/.xingcha/skills/` 下的 `SKILL.md` / `*.md` 会作为 skill 列出；
  agent 通过 `skill` 工具按需加载正文。项目目录同名 skill 覆盖用户目录。

## 上下文与会话

- 会话是**追加式事件日志** `~/.xingcha/sessions/<id>.jsonl`：消息和待办都是日志的投影，
  日志是唯一真源；失败的模型请求记为 `assistant/attempt`，不进入模型上下文。
- 每轮开始前估算 token，超过阈值（默认 12 万 × 0.85）自动压缩；压缩写入一条
  `messages/replace` 视图事件，原始历史仍然保留、可追溯。
- 每一轮后自动追加保存；`--resume` 继续，`--fork` 从会话前缀开新分支，原会话不受影响。
- `/trace` 查看事件轨迹、token 用量（含缓存命中字段）和每个工具的耗时。
- 子代理（`task` 工具）跑在独立的临时会话里，只把结论回传给主代理，节省主上下文。
- 运行中可以输入「停止」（TUI / REPL）或按 Ctrl+C（REPL）中断当前任务；
  输入其它文字会作为“补充提醒”在下一步并入当前任务；输入 `/next 任务`
  会在本轮结束后作为新任务排队。bash 命令执行中也会响应停止。
- 旧版 `sessions/<id>.json` 仍可读取，并在下次保存时自动迁移为 JSONL。

## 目录结构

```
xingcha/
├─ config.toml              # 本机配置（含密钥，gitignored）
├─ config.example.toml
├─ pyproject.toml
├─ tests/                   # pytest 单元测试
├─ docs/                    # 设计笔记（DeepSeek Harness 调研）
└─ src/xingcha/
   ├─ cli.py                # 命令行入口 / REPL
   ├─ config.py             # 配置加载与校验
   ├─ errors.py             # 统一异常类型
   ├─ util.py               # 共用小工具（截断等）
   ├─ core/                 # 引擎
   │  ├─ agent.py           # 主循环、工具调度、子代理
   │  ├─ board.py           # 共享任务板（Agent Teams）
   │  ├─ llm.py             # LLM 门面（Anthropic / OpenAI 兼容）
   │  ├─ openai_llm.py      # OpenAI 兼容 Chat Completions 适配
   │  ├─ mcp.py             # MCP stdio 客户端
   │  ├─ prompt.py          # 系统提示词
   │  ├─ instructions.py    # XINGCHA.md / AGENTS.md 加载
   │  ├─ skills.py          # skill 发现与解析
   │  ├─ permissions.py     # 权限判定
   │  ├─ compact.py         # 上下文压缩
   │  └─ session.py         # 会话持久化
   ├─ tools/                # 能力
   │  ├─ __init__.py        # 包入口：导出注册表并加载内置工具
   │  ├─ registry.py        # Tool 定义与注册装饰器
   │  ├─ paths.py           # 路径解析助手
   │  ├─ files.py           # read_file / write_file / edit_file
   │  ├─ search.py          # list_dir / glob / grep
   │  ├─ guards.py          # 危险命令守卫（pre-execute 策略钩子）
   │  ├─ shell.py           # bash
   │  ├─ web.py             # web_fetch
   │  ├─ skills.py          # skill（按需加载）
   │  ├─ todo.py            # todo_write
   │  ├─ subagent.py        # task
   │  ├─ workflow.py        # workflow（顺序/并行多步计划）
   │  ├─ board.py           # board（共享任务板）
   └─ ui/                   # 终端呈现
      ├─ console.py         # 输出、工具渲染、确认交互
      ├─ banner.py          # 启动大字与渐变着色
      ├─ tui.py             # 可选的全屏 Textual 界面
      └─ cjk_art.py         # 内嵌的「星槎」字符画
```

## 扩展：新增一个工具

在 `src/xingcha/tools/` 新建一个模块（如 `my_tools.py`），用 `@tool` 注册，
再在 `tools/__init__.py` 的导入列表里加上模块名即可：

```python
from .registry import tool

@tool(
    "my_tool",
    "这个工具做什么，模型据此决定何时调用",
    {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]},
    read_only=True,   # 只读工具不触发权限确认
)
def my_tool(ctx, x: str) -> str:
    return f"got {x}, cwd={ctx.cwd}"
```

`ctx` 上可用：`ctx.cwd`、`ctx.config`、`ctx.ui`、`ctx.session`、`ctx.llm`、
`ctx.depth`、`ctx.spawn_subagent(description, prompt)`。

## 测试

`uv sync` 会安装 pytest（dev 组）。单元测试不联网，覆盖配置分层 / profile / 密钥打码、
文件工具（含 CRLF 保留）、搜索工具、权限模式与规则、工具参数校验、危险命令守卫、
工作区约束、skills 与项目指令、workflow 顺序/并行、任务板、OpenAI 兼容适配、
MCP stdio 客户端、trace 查看与 TUI 冒烟，以及会话事件投影 / fork / 旧格式迁移：

```powershell
uv run pytest
```

## 已知限制

- 只读工具在一个批次内并行执行；写文件、命令等非并发安全工具仍串行。
- `workspace` 只约束工具参数里的 `path` / `cwd`，不是操作系统级沙箱。
- MCP 只实现 stdio 传输与 tools 能力，未实现 resources / prompts / HTTP 传输。
- 暂无用户自定义 hooks（内部策略钩子已用于危险命令与工作区检查）。
- TUI 是可选依赖（`uv sync --extra tui`），功能较基础。
- TUI 会渲染 Markdown；LaTeX 公式转换为 Unicode / 代码块近似（不是 LaTeX 排版），
  且助手消息在生成完成后整段渲染。

## License

MIT
