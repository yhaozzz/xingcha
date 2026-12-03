# 星槎 · Xingcha

[中文](README.md) · **English**

Xingcha (星槎) comes from the Jin-dynasty *Bowuzhi*: someone rode a raft and
reached the Milky Way. The name means "a boat bound for the stars" — a
standalone general-purpose agent covering the core of Claude Code: reading and
writing files, running commands, searching code, fetching web pages, keeping a
todo list, delegating to subagents, compacting context, and saving/resuming
sessions.

It does not depend on Claude Code. It talks to models over the **Anthropic
Messages protocol**. The default configuration points at DeepSeek's official
compatibility endpoint `https://api.deepseek.com/anthropic` with the
`deepseek-flash` model — the same endpoint Claude Code uses on this machine.
Any Anthropic-compatible endpoint (official API, proxy, gateway) works by
editing `config.toml`.

## Benchmark

![Xingcha vs Claude Code: five tasks](docs/five-task-comparison.png)

Same `deepseek-flash`, five small deterministic tasks, both auto-approved:

- Success: **5/5 vs 5/5**
- Total prompt tokens: **106,806 vs 427,697 (≈4.0×)**
- Turns: **32 vs 36**; output tokens are nearly equal (5,061 vs 4,972)

The advantages are a lighter fixed context, cheaper long sessions and
cache-friendly prompts; completion and turn counts match on these tasks.
The fixtures are small and do not represent large repositories; see the
[five-task report](docs/five-task-comparison.md).

## Quick start

```powershell
git clone https://github.com/yhaozzz/xingcha.git
cd xingcha

# The repository contains no secrets: copy the example config and add your key
Copy-Item config.example.toml config.toml

uv sync

# Interactive (shows the large 星槎 banner)
uv run xingcha

# One-shot
uv run xingcha "count the .py files under src and print the three largest"

# Auto-approve everything (unattended / batch use)
uv run xingcha --yes "translate the TODO section of the README into English"

# Resume the most recent session
uv run xingcha --resume

# Full-screen TUI (requires uv sync --extra tui)
uv run xingcha --tui
# In the TUI: /exit /clear /trace; ctrl+↑ / ctrl+↓ jump between questions
```

The banner appears in interactive terminals only: the Chinese name uses
embedded half-block art (rendered from SimSun, with a lavender → ice blue →
mint gradient) and a large or small variant chosen by terminal width — no font
or imaging library is needed at runtime. Any other text falls back to a figlet
latin font. Configure it under `[ui]`.

## Configuration

`config.toml` is not in the repository (it is `.gitignore`d). Copy the example
and add your key first:

```powershell
Copy-Item config.example.toml config.toml
```

Config files are layered (later layers win): `~/.xingcha/config.toml` →
`./config.toml` → `./xingcha.toml`. A named profile selected with
`--profile fast` (or `XINGCHA_PROFILE`, or `[agent] profile`) is merged on top.
`xingcha --dump-config` prints the resolved result with the API key masked.

Options:

```toml
[provider]
base_url  = "https://api.deepseek.com/anthropic"
api_key   = "sk-..."
model     = "deepseek-flash"
max_tokens = 8192
# protocol = "anthropic"   # anthropic | openai (OpenAI-compatible chat completions)

[permissions]
mode = "ask"   # ask | auto | deny

[shell]
program = "auto"   # auto | powershell | bash
timeout = 120

[ui]
banner = true      # show the large banner on startup
text   = "星槎"    # Chinese text uses the embedded art; other text falls back to figlet
font   = "slant"   # figlet fallback font: slant / big / standard / small / ansi_shadow / script / doom
```

For an OpenAI-compatible endpoint set `protocol = "openai"`; `base_url` usually
needs to include `/v1` (for example `https://api.deepseek.com/v1`). MCP servers
are configured under `[mcp.servers.<name>]` (stdio) and exposed as
`mcp__<server>__<tool>`; see `config.example.toml` for the full shape.

Precedence: CLI flags > environment variables > profile > file layers > defaults.
Environment variables: `XINGCHA_BASE_URL` / `XINGCHA_API_KEY` /
`XINGCHA_MODEL` / `XINGCHA_PROFILE` (legacy `ASTRA_*` / `MYAGENT_*` names are
still accepted), and also
`ANTHROPIC_BASE_URL` / `ANTHROPIC_AUTH_TOKEN` / `ANTHROPIC_MODEL`.

> `base_url` must include the `/anthropic` suffix (DeepSeek compatibility-layer
> path rule). On 401 check `api_key`; on 404 check that `base_url` is complete.

## Command line

```
xingcha [task...]                    interactive or one-shot
  -c, --config PATH                config file
  -m, --model NAME                 override the model
      --base-url URL               override the endpoint
      --protocol anthropic|openai  override the API protocol
      --permission ask|auto|deny|plan  override the permission mode
      --profile NAME               config profile to apply
      --dump-config                print the resolved config (secrets masked) and exit
      --yes                        shorthand for --permission auto
      --resume [SESSION_ID]        resume a session (default: latest)
      --fork [SESSION_ID]          fork a session into a new one (default: latest)
      --show-trace [SESSION_ID]    print a session trace report and exit
      --tui                        full-screen Textual UI (requires the tui extra)
      --cwd DIR                    working directory for the agent
      --no-color                   disable colored output
```

Interactive commands: `/help`, `/exit`, `/clear`, `/compact`, `/trace`, `/todos`.

## Tools

| Tool | What it does | Confirmation |
|---|---|---|
| `read_file` | Read a file with numbered lines | No |
| `write_file` | Write or overwrite a whole file | Yes |
| `edit_file` | Exact string replacement | Yes |
| `list_dir` | List a directory | No |
| `glob` | Find files by pattern, e.g. `**/*.py` | No |
| `grep` | Regex search file contents | No |
| `bash` | Run shell commands (PowerShell by default on Windows) | Yes |
| `web_fetch` | Fetch a page as readable text | No |
| `todo_write` | Maintain a task checklist | No |
| `task` | Delegate a self-contained subtask to a subagent | No (the subagent's own actions are still permission-gated) |
| `workflow` | Run an ordered multi-step subagent plan and return each report | No (inner actions are still permission-gated) |
| `board` | Shared task board to coordinate subagents (add / list / update) | No |
| `skill` | Load a project skill (Markdown instructions) by name | No |

`bash` hard-blocks clearly destructive commands (`rm -rf /`, formatting a
disk, shutdown, ...) in every mode.

## Permission model

- Default `ask`: prompts `y/n/a` before writing, editing or running commands
  (a = always allow that tool for this session).
- `auto`: never asks; useful with `--yes` for batch runs.
- `deny`: read-only; blocks all writes and commands.
- `plan`: read-only; blocks writes and commands so the agent can propose a plan.
- Rules: `allow` / `deny` lists such as `"bash:git status*"` or
  `"write_file:*.env"`; deny wins even with `--yes`.
- `workspace`: keeps `path` / `cwd` arguments inside a directory (advisory for
  shell command text, not a hard sandbox).
- In a non-interactive terminal, operations that need confirmation are denied
  unless `--yes` is given.

## Project instructions and skills

- `XINGCHA.md` / `AGENTS.md` are loaded from the working directory and its
  ancestors and appended to the system prompt (up to 32KB).
- `SKILL.md` / `*.md` files under `~/.xingcha/skills/` and
  `<project>/.xingcha/skills/` are listed as skills; the agent loads one on
  demand with the `skill` tool. A project skill overrides a user skill with the
  same name.

## Context and sessions

- A session is an **append-only event log** at
  `~/.xingcha/sessions/<id>.jsonl`: messages and todos are projections, the log
  is the source of truth. Failed requests are recorded as `assistant/attempt`
  events and never enter model history.
- Before each turn the token count is estimated; past a threshold (default
  120k × 0.85) older turns are compacted. Compaction writes a
  `messages/replace` view event, so the original history stays auditable.
- Every turn is appended to disk; `--resume` continues a session and `--fork`
  branches one into a new session without touching the original.
- `/trace` shows the event timeline, token usage (including cache fields) and
  per-tool timings.
- The `task` tool runs subagents in a separate temporary session and returns
  only their conclusion, keeping the main context small.
- While a run is in progress, type "stop" (TUI / REPL) or press Ctrl+C (REPL)
  to cancel it. Other text is a steering reminder delivered on the next step;
  `/next <text>` queues a new turn after the current one. Long-running bash
  commands also honour cancellation.
- Legacy `sessions/<id>.json` snapshots are still readable and migrate to JSONL
  on the next save.

## Layout

```
xingcha/
├─ config.toml              # local config (contains a secret, gitignored)
├─ config.example.toml
├─ pyproject.toml
├─ tests/                   # pytest unit tests
├─ docs/                    # design notes (DeepSeek Harness research)
└─ src/xingcha/
   ├─ cli.py                # CLI entry / REPL
   ├─ config.py             # config loading and validation
   ├─ errors.py             # shared exception types
   ├─ util.py               # shared helpers (truncation, ...)
   ├─ core/                 # engine
   │  ├─ agent.py           # main loop, tool dispatch, subagents
   │  ├─ board.py           # shared task board (agent teams)
   │  ├─ llm.py             # LLM facade (Anthropic / OpenAI-compatible)
   │  ├─ openai_llm.py      # OpenAI-compatible chat completions adapter
   │  ├─ mcp.py             # MCP stdio client
   │  ├─ prompt.py          # system prompt
   │  ├─ instructions.py    # XINGCHA.md / AGENTS.md loader
   │  ├─ skills.py          # skill discovery and parsing
   │  ├─ permissions.py     # permission decisions
   │  ├─ compact.py         # context compaction
   │  └─ session.py         # session persistence
   ├─ tools/                # capabilities
   │  ├─ __init__.py        # package entry: exports registry, loads built-ins
   │  ├─ registry.py        # Tool definition and @tool decorator
   │  ├─ paths.py           # path helpers
   │  ├─ files.py           # read_file / write_file / edit_file
   │  ├─ search.py          # list_dir / glob / grep
   │  ├─ guards.py          # destructive-shell guard (pre-execute policy hook)
   │  ├─ shell.py           # bash
   │  ├─ web.py             # web_fetch
   │  ├─ skills.py          # skill (load on demand)
   │  ├─ todo.py            # todo_write
   │  ├─ subagent.py        # task
   │  ├─ workflow.py        # workflow (sequential/parallel multi-step plan)
   │  ├─ board.py           # board (shared task board)
   └─ ui/                   # terminal presentation
      ├─ console.py         # output, tool rendering, confirmation
      ├─ banner.py          # startup banner and gradient
      ├─ tui.py             # optional full-screen Textual UI
      └─ cjk_art.py         # embedded 星槎 art
```

## Adding a tool

Create a module under `src/xingcha/tools/` (e.g. `my_tools.py`), register it
with `@tool`, then add the module name to the import list in
`tools/__init__.py`:

```python
from .registry import tool

@tool(
    "my_tool",
    "What this tool does; the model uses this to decide when to call it",
    {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]},
    read_only=True,   # read-only tools skip the permission prompt
)
def my_tool(ctx, x: str) -> str:
    return f"got {x}, cwd={ctx.cwd}"
```

`ctx` exposes `ctx.cwd`, `ctx.config`, `ctx.ui`, `ctx.session`, `ctx.llm`,
`ctx.depth` and `ctx.spawn_subagent(description, prompt)`.

## Tests

`uv sync` installs pytest (dev group). The unit tests run offline and cover
config layering / profiles / secret masking, file tools (including CRLF
preservation), search tools, permission modes and rules, tool argument
validation, destructive-shell guards, workspace constraints, skills and
project instructions, workflow sequential/parallel, the task board, the
OpenAI-compatible adapter, the MCP stdio client, trace viewing and a TUI smoke
test, plus session event projection / fork / legacy migration:

```powershell
uv run pytest
```

## Known limitations

- Read-only tools run in parallel within a batch; mutating tools (writes,
  shell, ...) stay serial.
- `workspace` only constrains `path` / `cwd` tool arguments; it is not an OS
  sandbox.
- MCP implements stdio transport and the tools capability only; resources,
  prompts and HTTP transport are not included.
- No user-defined hooks yet (internal policy hooks handle destructive shell
  commands and workspace checks).
- The TUI is an optional dependency (`uv sync --extra tui`) and is fairly
  basic.
- The TUI renders Markdown; LaTeX is approximated with Unicode/code blocks
  (not typeset), and assistant messages are rendered once generation finishes.

## License

MIT
