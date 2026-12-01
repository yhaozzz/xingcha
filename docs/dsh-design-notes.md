# DeepSeek Harness（dsh）设计笔记

> 调研日期：2026-12-01。只阅读官方站点、官方文档与 GitHub 页面，未下载或克隆源码。
> 用途：作为 xingcha 下一轮改造的参考。事实与「对我们的启示」分开标注。

## 0. 定位

- 官方口号：**Agent = Model + Harness**；「一切皆插件」，构建在 Cordis 微内核上。
- 开源 MIT，处于 public preview，官方明确说明会有破坏性变更。
- 同一套内核提供多种入口 profile：`web` / `headless` / `sdk` / `sdk-minimal` / `acp`。
- 面向日常任务、编码与自定义 harness；官方页面强调插件化扩展、插件管理、运行时 trace、定时任务。

## 1. 值得借鉴的设计

### 1.1 会话是唯一真源（append-only event log）

- `Session` 是不可变、只追加的事件日志；`seq` 连续，事件带 epoch 时间。
- 模型可见的消息由 `deriveMessages()` 从事件投影而来，**不单独存储**。
- 成功输出记为 `assistant/message`；失败、取消、重试记为 `assistant/attempt`——失败也留痕，但不伪造模型历史。
- `fork()` 复制精确前缀并打 lineage 标记；resume 恢复前缀；transcript 读原始事件（而不是被压缩替换后的 surface）。
- 事件不可变并深冻结；未知事件必须显式标记为可忽略，否则拒绝重建，避免静默损坏。
- 投影缓存：尾部增长很便宜；替换或投影变更才重建。

**启示**：把 xingcha 的 session 从「消息快照 JSON」升级为「追加式事件日志 + 消息投影」，天然获得重放、审计、fork、失败留痕。压缩只改投影，不改事实。

### 1.2 turn / step 生命周期

- 一个 turn 包含 0..N 个 step；一个 step = 一次模型请求 + 它触发的工具批次。
- 请求组装完成后冻结再派发；重试沿用快照的模型选择，不重复组装或 pre-step。
- 取消语义贯穿请求与执行。

**启示**：把「轮」的定义写进代码结构与事件类型，重试/取消/超时才有确定语义。

### 1.3 工具管线

- `ToolDefinition` = 模型可见 schema + 输出契约 + execute + 宿主执行元数据 + 可选 presenter；`schemas()` 只暴露 name/description/parameters。
- 注册表分作用域：全局 + per-agent；scope 注册覆盖全局；allow/deny 交集过滤继承的工具。
- 执行分三段：`pre-execute`（allow / deny / cancel / ask）→ `execute` → `post-execute`（可替换内容或值、附加上下文、阻断并给纠正反馈）；`result` 观察者只读。
- **拒绝是单调的**：guard 只能拒绝，任何监听器顺序都无法把拒绝翻成允许。
- 并发安全由工具显式声明（只有 `true` 才并行），非并发安全工具形成 barrier。
- 结构化错误码：`INVALID_ARGS` / `UNKNOWN_TOOL` / `TOOL_TIMEOUT` / `APPROVAL_REJECTED` 等。

**启示**：权限、审计、限流、并发、错误处理都应挂在工具管线上，而不是散落在工具实现里。

### 1.4 权限与沙箱

- 基础 bundle 自带 sandbox 与 approval policy；文件系统、shell、持久终端都通过 seam 提供，可整体替换为远程沙箱。
- 官方产品页可见 `Workspace Write` 模式与实验性的 `Auto approval review`。

**启示**：权限应当是可替换的策略层；沙箱至少要做到「路径/命令可约束」。

### 1.5 配置分层

- 组合顺序：profile bundles → profile `cordis.patch.yml` → home patch → `--patch` 覆盖。
- 从空 entry list 逐层应用；patch 按 id 替换配置或插入条目；`--dump-config` 查看最终组合结果。

**启示**：配置是「组合」而不是「分叉」；提供 `--dump-config` 能极大降低排障成本。

### 1.6 子代理与工作流

- 子代理是 capability seam：可以是新建子 agent、委托一个 turn，甚至转发给别的产品。
- workflow：模型编写 JS 编排脚本（允许顶层 await，返回 JSON），按需 spawn 子代理；meta/args 只作为数据校验，不执行脚本文本。
- 结果语义只有 `completed` / `cancelled` / `error`；错误必须显式抛出，不允许静默降级。
- 事件恰好一次配对，run 持久化到父 session，缺尾记录视为中断证据。

**启示**：复杂任务可以让模型写「编排脚本」，主循环保持简单；失败语义要写死。

### 1.7 能力 seam（以 web 为例）

- 拆成三层：Service Definition（`ctx.web`、类型、provider 注册与选择规则、错误词汇）、Provider（search/fetch 实现）、Consumer（模型可见的 `web_search` / `web_fetch` 工具）。
- 换 provider 不改变模型契约；多个可用 provider 且未指定时直接报歧义错误，而不是按顺序随便选。
- `available()` 是廉价本地检查，不做网络请求；HTTP 非 2xx 仍算一次成功获取，状态码作为资源状态返回。

**启示**：把「能力」与「工具外观」解耦；工具名与 schema 是稳定契约。

### 1.8 上下文与缓存友好

- 只追加日志 + 稳定的系统提示前缀（作为 surface node 0）有利于 prefix cache。
- 压缩通过 surface replacement 隐藏区间，但事件原文保留，transcript 仍可追溯。
- 说明：社区文章提到「KV-cache 命中率 99.93%、节省 80%+ token」，属于厂商/第三方说法，未独立验证。

**启示**：历史尽量只追加、少重写；压缩应是「视图」而不是「销毁」。

### 1.9 发布与工程实践

- MIT + 第三方许可证清单；预览期明确告知破坏性变更。
- 文档先行：architecture / safety / development / AGENTS.md 分册。
- 插件发现使用 GitHub topic `dsh-plugin`；仓库按 apps / packages / native / python / benchmarks / snapshots 分区。

**启示**：预期管理、文档结构、生态发现机制都值得照搬。

### 1.10 可观测性

- 运行时 trace：timeline、turns、tool calls、耗时、payload、schema。
- 定时任务（如每周五 17:00 生成周报）、插件管理面板。

**启示**：每轮 usage、工具耗时、失败原因应可查看，而不只是打印在滚动日志里。

## 2. 映射到 xingcha（下一步候选，按优先级）

### P0（已在 0.2.0 落地）

1. **Session 事件化**：`sessions/<id>.jsonl` 追加式事件日志；`derive_messages()` 投影；兼容读取旧的 JSON 快照；支持失败 `attempt` 事件、`--fork`。
2. **工具管线**：`pre_execute` / `post_execute` 钩子；`ToolError` 带 code；只读工具显式并发；参数做轻量校验。
3. **用量与轨迹**：每轮记录 input/output/cache token 与工具耗时；`/trace` 查看当前会话轨迹。

### P1

4. **配置分层**：全局 `~/.xingcha/config.toml` + 项目 `xingcha.toml` + 环境变量/CLI；`--dump-config`；命名 profile（不同模型/端点）。
5. **权限策略**：allow/deny 规则（命令前缀、路径 glob）、`plan` 只读模式、cwd 约束。
6. **项目知识**：自动加载 `AGENTS.md` / `XINGCHA.md`；支持 `skills/` 目录（按需注入）。

### P2

7. 脚本式子代理编排（已完成：workflow 顺序/并行）、任务板（已完成：board）、MCP（已完成 stdio + tools）、多 provider（已完成 Anthropic / OpenAI 兼容）。
8. 结构化 trace 界面（已完成：/trace、--show-trace）、TUI（已完成可选 Textual 界面）。

### 暂不做

- Cordis 级插件热插拔、Web UI、完整 OS 级沙箱（与当前 CLI 定位不匹配）。

## 3. 一句话原则

- 日志是唯一真源，消息只是投影。
- 请求不可变、可取消；失败也留痕。
- 工具管线三段式；拒绝单调、不可翻转。
- seam 是替换单位，不是 if 分支。
- 配置是组合，不是分叉。
- 预览期明确破坏性变更；文档先行。

## 4. 来源

- 官方产品页：https://www.deepseek.com/en/harness/
- GitHub：https://github.com/deepseek-ai/deepseek-harness
- 官方参考文档索引：https://deepseek-harness.github.io/deepseek-harness/reference/index.md
- Session：https://deepseek-harness.github.io/deepseek-harness/reference/subsystems/session.md
- Tools：https://deepseek-harness.github.io/deepseek-harness/reference/subsystems/tools.md
- Workflow：https://deepseek-harness.github.io/deepseek-harness/reference/subsystems/workflow.md
- Web seam：https://deepseek-harness.github.io/deepseek-harness/reference/subsystems/web.md
- 社区解读（仅作旁证）：Tencent Cloud、Aliyun、Huawei Cloud 开发者社区相关文章
