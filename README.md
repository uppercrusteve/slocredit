# slocredit [![CI](https://github.com/uppercrusteve/slocredit/actions/workflows/ci.yml/badge.svg)](https://github.com/uppercrusteve/slocredit/actions/workflows/ci.yml)

离线、确定性的 SRE 可靠性算术 CLI：算清 SLO 还剩多少错误预算、当前 burn rate、多久会烧完，并给出多窗口多燃烧率告警的阈值规划——纯标准库、不联网、不调用模型。

> **TL;DR (English):** slocredit is a zero-dependency, offline Python CLI for SLO arithmetic. `budget` turns target/window/good/total events into allowed bad events, consumed/remaining error budget, achieved SLI, burn rate and constant-rate time-to-exhaustion with a HEALTHY/EXHAUSTED verdict. `burn` produces a three-tier multi-window, multi-burn-rate alert planning table (error-ratio thresholds, budget consumed if sustained, time to exhaust full budget, PAGE/TICKET). It is deterministic arithmetic under explicit assumptions — not a Prometheus/Alertmanager config generator, a live monitor, or a substitute for SLI design and incident judgment.

## 做什么

- **`budget`：错误预算体检**
  - 输入 SLO 目标百分数（如 99.9）、统计窗口天数（默认 30）与窗口内 `good`/`total` 事件数（请求、事件或分钟数都行，`--unit` 只影响显示）。
  - 计算：坏事件 `bad = total - good`、允许坏 `total × (1 - target/100)`、已消耗比例、剩余坏事件与剩余比例、实际达成 SLI、`burn rate = 实际错误率 / 允许错误率`。
  - `status`：`HEALTHY` 或 `EXHAUSTED`（预算已用 ≥100%，即使 SLI 刚好等于目标也算 0 剩余、EXHAUSTED）；`slo_met` 表示达成 SLI 是否 ≥ 目标。
  - `hours_to_exhaustion_at_current_rate`：剩余可坏事件 ÷ 当前平均每小时坏事件（没有坏事件则 `null`；已耗尽则 0），假设当前速率恒定，只作规划提示。
- **`burn`：多窗口多燃烧率告警规划**
  - 输入 SLO 目标与预算窗口（默认 30 天）；输出三档（受 Google SRE Workbook 多窗口多燃烧率思路启发的默认值，非厂商产品规则）：
    - `fast_burn`：14.4x，长窗 1h + 短窗 5m，PAGE；
    - `medium_burn`：6x，长窗 6h + 短窗 30m，PAGE；
    - `slow_burn`：1x，长窗 72h + 短窗 6h，TICKET。
  - 对每档计算：错误率阈值 = `burn_rate × (1 - target)`；长窗持续会消耗的预算比例 = `burn_rate × 长窗小时 / 窗口小时`；耗尽全部预算所需时间 = `窗口小时 / burn_rate`。另给出窗口内允许的坏时间分钟数 `window_hours × 60 × (1 - target)`。
- 两种输出：中文人类可读报告，或 `--json` 机读结果（含 `inputs`/指标/`assumptions`）。**确定性**：同一输入结果逐字节一致。

## 怎么跑

```bash
# 1) 99.9% / 30 天：43210 个请求里 10 个坏请求（已用 23.14%，剩 76.86%，HEALTHY）
python slocredit.py budget --target 99.9 --window 30 --good 43200 --total 43210
# -> 允许坏 43.21；已用 10（23.14%）；burn 0.2314x；按当前速率约 2391.12h 耗尽

# 2) 同样的预算口径下超支：100000 个里坏 110 → EXHAUSTED（已用 110%）
python slocredit.py budget --target 99.9 --window 30 --good 99890 --total 100000

# 3) 多窗口燃烧率告警规划（99.9% / 30 天）
python slocredit.py burn --target 99.9 --window 30
# -> 14.4x: 错误率阈值 1.44%，长窗 1h 消耗 2% 预算，50h 烧完全部预算，PAGE
# -> 6x: 0.6%，长窗 6h 消耗 5%，120h，PAGE；1x: 0.1%，长窗 72h 消耗 10%，720h，TICKET

# 4) 机器可读 / 时间型 SLI（用分钟做 good/total）
python slocredit.py budget --target 99.9 --good 43190 --total 43200 --unit minutes --json
python slocredit.py burn --target 99.95 --window 28 --json
```

零第三方依赖，Python 3.9+（只用标准库 `math`/`argparse`/`json`）。退出码：`0` 计算完成（EXHAUSTED 也算完成，状态看输出字段）；`2` 输入/参数错误。`--unit` 只用于显示与 JSON 记录，不做单位换算。

```bash
python -m unittest discover -s . -t .     # 16 个 unittest
```

## 公式与示例（可手算复核）

- `allowed_bad = total × (1 - target/100)`；`bad = total - good`；`error_ratio = bad/total`；`sli_pct = good/total × 100`。
- `burn_rate = error_ratio / (1 - target/100)`；在整段窗口上 `consumed_pct = burn_rate × 100`，`remaining_pct = 100 - consumed_pct`。
- `hours_to_exhaustion = remaining_bad / (bad / (window_days × 24))`（bad=0 时无耗尽；remaining_bad≤0 时为 0）。
- 99.9% / 30 天：允许坏时间 = 43.2 分钟；fast burn 阈值 = `14.4 × 0.001 = 1.44%`；持续长窗 1h 消耗 `14.4 × 1 / 720 = 2%` 预算；烧完全部预算 `720/14.4 = 50h`；6x 与 1x 同理。
- 换窗口/目标会改阈值与消耗比例：例如 99.95% / 28 天 → fast 阈值 0.72%，长窗 1h 消耗约 2.14%，全部预算约 46.67h；这些只是同一公式的代入结果。

## CI

GitHub Actions 在 `push`、`pull_request`、`workflow_dispatch` 时用 Python 3.10、3.12、3.13 跑同一套 16 个 unittest；权限最小 `permissions: contents: read`，`timeout-minutes: 10`，并按 concurrency 取消同一 ref 的旧运行（`.github/workflows/ci.yml`）。上面的 badge 即该工作流状态。

## 诚实边界

- **只做算术，不是监控**：不连接 Prometheus/Alertmanager/Datadog 等，不拉取时序数据，不解析 PromQL/日志，不生成可直接上线的告警 YAML；`good`/`total`/`target`/`window` 都必须由你从真实监控口径提供。
- **SLI 设计不在范围内**：不判断你的 SLI 是否真的反映用户体验、是否按请求/分钟/会话计、是否应排除某些状态码；不建模延迟分布/长尾、流量昼夜与周末波动、多区域聚合、错误预算策略按团队/产品拆分。
- **burn 规划是启发式**：14.4x/6x/1x 与 1h+5m、6h+30m、72h+6h 是公共 SRE 实践中的一档默认值，不是法规、SLA 或任何厂商认证；真实系统常需按流量规模、告警噪声、值班成本调阈值并做多窗口联动/去重/抑制。短窗是否同时满足、告警冷却与路由都不在本工具计算内。
- **hours_to_exhaustion 的假设**：假定当前平均坏事件速率在未来保持恒定；真实故障是突发/间歇的，这个数只能帮助判断量级，不是预测；没有坏事件时不给出耗尽时间（不是"永不出错"的承诺）。
- **边界相等**：消耗刚好 100% 时 `exhausted=true`、`status=EXHAUSTED`，即使 `sli_met=true`（SLI 刚好等于目标但预算已为 0）；浮点显示有舍入，敏感断言请用 JSON 数值按自身精度比较。
- **不构成 SLA/合同/财务或合规意见**：错误预算不自动等于可违反合同的额度；赔付、信用额度、审计要求请咨询相应负责人。

## 上游

- 问题域来自 2026-12-26 nightshift 雷达（`radar/2026-12-26/raw.json` 205 条、`scored.json` 205 条，A/B/C = 6/106/93）的 `rajrules21/sre-agent-skills`（GitHub API 元数据 MIT，雷达时 19 stars，创建于 2026-12-24，14 个 SRE/DevOps/Platform Engineering agent skills，描述 "...14 production-ready SRE, DevOps & Platform Engineering Agent Skills..."，来源 `search:skills created:>2026-12-19 stars:>5`）。其 `promql-alert-noise-auditor` 等技能聚焦告警噪声与值班场景；本工具抓住其中「错误预算/告警阈值」的确定性算术，做成独立离线 CLI，而非再写一个 skill 或 PromQL 规则 lint。
- 只读了上游公开 README 与文件树以确认问题域/许可；未复制其 `SKILL.md` 文本、脚本或任何规则，也没有读取其它上游代码。详见 `upstream.md`。

## 许可

MIT，见 `LICENSE`。代码、测试与文档为本仓原创。

## 原创

- 零依赖纯标准库实现：`budget` 错误预算/燃烧率/耗尽时间算术与 `burn` 三档多窗口多燃烧率规划表，独立设计的 CLI、JSON 契约与中文报告。
- 边界与安全输入校验：target∈(0,100)、window>0、good/total 非负有限、good≤total、total>0、unit 非空；拒绝 NaN/Inf；错误统一 `InputError` 退出码 2；计算确定性可复算。
- 全部 16 个 unittest 自写：健康/超支/零坏事件/恰好用光边界、不同目标与单位（requests/minutes）、目标松紧单调性、`burn` 30d/99.9 参考值（阈值 1.44%/0.6%/0.1%、长窗消耗 2%/5%/10%、耗尽 50/120/720h、PAGE/PAGE/TICKET）、99.95/28d 与 99/7d 窗口缩放、公式不变量、input 校验、CLI JSON/人工输出/确定性/退出码 2、`--version`/`--help` 与格式化文本。
