# 星槎 vs Claude Code：五任务实测

> 2026-12-01 · 同一模型 `deepseek-flash` · 双方自动放行工具 · 结果由测试/校验脚本判定

![五任务对比](five-task-comparison.png)

## 结果

| 任务 | 星槎 成功/轮 | 星槎 prompt | CC 成功/轮 | CC prompt | 输出 星槎/CC | 用时 星槎/CC |
|---|---|---:|---|---:|---|---:|
| Task 1 · 修 bug | ✓ / 6 | 19,828 | ✓ / 6 | 80,578 | 710 / 532 | 11.7s / 9.4s |
| Task 2 · 实现功能 | ✓ / 6 | 19,546 | ✓ / 7 | 81,310 | 992 / 776 | 12.6s / 9.3s |
| Task 3 · 重构 | ✓ / 7 | 22,759 | ✓ / 7 | 81,557 | 887 / 816 | 11.7s / 10.5s |
| Task 4 · 仓库问答 | ✓ / 4 | 11,322 | ✓ / 7 | 48,048 | 343 / 587 | 7.0s / 7.2s |
| Task 5 · 多步自动化 | ✓ / 9 | 33,351 | ✓ / 9 | 136,204 | 2,129 / 2,261 | 17.8s / 19.3s |
| **合计** | **5/5 / 32** | **106,806** | **5/5 / 36** | **427,697** | 5,061 / 4,972 | 60.8s / 55.7s |

## 星槎的优势

- **上下文开销明显更低**：prompt token 合计约 Claude Code 的 **1/4**（106.8k vs 427.7k），
  新增输入约 **1/5.5**（15.2k vs 83.0k）。
- **完成度不输**：5 个确定性任务双方 5/5 成功，轮数 32 vs 36；
  仓库问答任务星槎用 4 轮，Claude Code 用 7 轮。
- **差距在上下文，不在回答**：输出 token 基本持平（5,061 vs 4,972），
  说明节省主要来自 harness 的固定提示与工具编排，而不是回答被压缩。
- **缓存友好**：追加式会话与稳定前缀让 DeepSeek 的前缀缓存持续生效；
  本次星槎缓存命中约 85.8%，Claude Code 约 80.6%。
- **可定制、可替换**：工具、skills、workflow、MCP、TUI 都可自己改；
  支持 Anthropic 与 OpenAI 兼容端点，换模型只改配置。

## 边界

- 5 个 fixture 都是几十行的 Python 小项目，**不代表大型仓库、长链路调试或跨模块重构**。
- 双方自动放行（星槎 `--yes`，Claude Code `--allowedTools`），没有比较权限交互体验。
- 重构任务只验证“行为不变”，没有自动评价代码风格或抽象质量。
- 同一个模型，测的是 harness 开销与工具编排，不是模型能力。
- 墙钟时间接近（60.8s vs 55.7s），省 token 不等于更快；这些小任务的延迟由 API 往返主导。

## 方法

- 每个任务准备两份完全相同的 fixture，分别放到独立目录运行，避免互相污染。
- 星槎：`python -m xingcha -c config.toml --yes "<prompt>"`。
- Claude Code：
  `claude -p "<prompt>" --output-format json --allowedTools Read Write Edit Glob Grep Bash PowerShell TodoWrite`。
- 判定：Task 1–3 运行 `python -m unittest`；Task 4 检查答案中的函数名与文件路径；
  Task 5 比对生成的 `report.json` 与期望值。
- prompt token = Σ(`input_tokens + cache_read_input_tokens`)；轮数 = assistant 消息数 / `num_turns`。

## 相关

- 可交互版本：[five-task-comparison.html](five-task-comparison.html)（浏览器打开，悬浮查看每项明细）。
- 同题固定开销对比：[token-comparison.html](token-comparison.html)。
- 评测 fixture 与 runner 在本地 `D:\Project\xingcha-eval`，按上面的任务描述可复现同一组 fixture。
