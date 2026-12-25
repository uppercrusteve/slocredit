# upstream — slocredit

## 借鉴了谁

- 主上游：`rajrules21/sre-agent-skills`（GitHub: https://github.com/rajrules21/sre-agent-skills ，MIT，雷达采集时 19 stars、9 forks；创建于 `2026-12-24T13:08:27Z`，pushedAt `2026-12-24T13:16:45Z`；14 个 SRE/DevOps/Platform Engineering skills，包含 `promql-alert-noise-auditor`、`incident-outage-digest`、`blameless-postmortem-reviewer` 等）。
- 选题信号：2026-12-26 `radar/2026-12-26/raw.json` 由 `search:skills created:>2026-12-19 stars:>5` 收录；`scored.json` 为 B 档 53.8（new、push≤3d、permissive）。当天 A 档多为大型 skill 合集；SRE/oncall 是明确高意图受众，而错误预算/燃烧率决策有具体金额与值班后果，现有 37 个已发布夜景仓库里没有 SRE 可靠性算术工具，因此选为候选 A。
- 另一个当日候选中 `alibaba/open-code-review`（Apache-2.0，61k★）被 lead 安排给 `diffscope`，`Ajian-Motion/ajian-motion`（MIT，283★）安排给 `bvhcheck`，与 `slocredit` 互不重叠。

## 借鉴了什么

- 只借鉴问题域：SRE 日常值班中的告警噪声与可量化可靠性决策；上游的 `promql-alert-noise-auditor` 提示「告警太多/阈值拍脑袋」是真实痛点，本工具把它收敛到可手算的 SLO 错误预算与燃烧率规划。
- 方法来自公开的 SRE 概念：错误预算 `(1 - SLO) × 总事件`、burn rate（实际错误率/允许错误率）、多窗口多燃烧率告警阈值（Google SRE Workbook 风格的三档启发式：14.4x/6x/1x 与短长窗口组合）。这些是行业通用算术，不是上游独有代码或规则文本。
- 未读取或复制上游 `skills/**/SKILL.md` 的正文、示例、脚本或其它文件；仅通过 GitHub API 读取 README 摘要、文件树与 license 元数据确认问题域与许可。未使用任何 vendored 代码。

## 许可

- 上游 `rajrules21/sre-agent-skills`：MIT（GitHub API `license.spdx_id = MIT`）。
- 本仓 `slocredit`：MIT，见 `LICENSE`，版权人 `slocredit contributors`。
- 只使用 Python 标准库（`math`、`argparse`、`json`、`sys`）；无第三方依赖、无网络、无模型调用。开发目录曾用名 `slocalc`，正式 slug 与工具名统一为 `slocredit`。

## 我们加了什么 / 原创边界

- 独立的离线 Python 单文件 CLI（不是 skill/plugin），两条子命令：
  - `budget`：输入 target/window/good/total/unit，输出 SLI、允许坏、已消耗/剩余比例、burn rate、HEALTHY/EXHAUSTED、slo_met、按恒定速率估算的耗尽小时数；覆盖恰好用光、超支、零坏事件、不同单位与百分数校验。
  - `burn`：输入 target/window，输出三档多窗口燃烧率规划（错误率阈值、长窗持续消耗预算比例、烧完全部预算所需小时、PAGE/TICKET）以及窗口内允许坏时间分钟数；随目标与窗口缩放。
- 统一 `InputError`/退出码 2、有限数/NaN/Inf 校验、确定性 JSON 与中文报告、`assumptions` 列表与 README 明确边界：不拉监控、不解析 PromQL、不生成上线告警配置、不替代 SLI 设计与事故判断；heuristic burn rates 不是厂商认证。
- 16 个离线 unittest 覆盖参考值、边界、公式不变量、单调性、窗口缩放、CLI 契约与格式化；上游没有可对照的本仓代码或测试。
