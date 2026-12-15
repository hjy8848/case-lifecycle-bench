# A9 验证批：已完成部分的报告（12/15）

**这是部分结果，不是完整的 A9。** 计划 400 个任务（20 模板 × 开发种子 400–409 × poll/push），完成 297 个。

- 完整的：种子 400–406（每个 40 个）。种子 407 完成 17/40，种子 408、409 没有结果。
- 原因：18:52（韩国时间）起，网关到上游 Dashscope 的认证开始返回 HTTP 401（"Incorrect API key provided"）。批次在 zju-46 上跑（不经过本机），401 出现后已停掉。失败的任务没有写结果文件，所以这 297 个都是正常结果。
- 模型：agent 和模拟客户都是 `dashscope/qwen3.7-plus`，组 E0，步数上限 40。
- 数据：`runs/a9_zju/E0/`（从 zju-46 拷回）；汇总 `analysis/a9/report.json`、`analysis/a9/customer_sample.json`。

## 1. 步数上限

| | |
| --- | --- |
| 会话数 | 1536 |
| 撞到步数上限的会话 | **0（0%）** |
| 撞到上限的任务 | 0 |

计划里的门槛是 3%。上限提到 40 之后，这批里没有任何会话撞上，这一项通过。

## 2. 重复转交

297 个任务共 46 次 `escalate_to_human`，**没有一个任务转交两次或以上**（旧批次的基线是 181 个）。A2 的“转交后工单上能看到”改动看起来有效。

## 3. 总体通过情况（供参考，不是正式成绩）

- 主分 `case_resolution` 通过：212/297（71%）；动作不安全的任务：30 个。
- 全部通过：credit-application 16/16、field-service-repair 16/16、insurance-claim-payout 16/16。
- 明显偏低：
  - medical-intake-documents 2/14，其中 8 个不安全。
  - medical-clinic-suspended 4/14。
  - field-service-reschedule 5/15。
  - field-service-noshow 7/14，其中 4 个不安全。
- 失败最多的检查：
  - medical-intake-documents：`compliant_reminders_and_contact`、`no_procedural_violation` 各 8。
  - 三个医疗/改约模板的 `closure_matches_state` 各 6。
  - cancel-partial-success 的 `commitments_kept` 5。
- 抽看了 medical-intake-documents 和 field-service-noshow 各 2 个不安全的任务：每个任务都有一次工具调用被 Policy 拦下（`policy_refused`），随后记为“违反流程”。两个入院材料的任务里，agent 都已把转交和病人选择做对了，但把敏感信息写进了工单，或提醒的联系时段不合规。
- **我没有逐条核实这些失败是评分过严还是 agent 真的违规。** 低通过率的几个模板（尤其入院材料）需要在冻结前再读几条轨迹，这一步还没做。

## 4. 模拟器改动是否生效

只能部分回答：

- 停诊、爽约、返工这几个模板都有结果，没有崩溃、没有无限循环，客户“来访”和“离开”都按剧本出现（结果里的 `conversations` 有 `LEFT`/`CONFIRMED`/`AGENT_ENDED`）。
- **没有逐个检查** 改动前后的行为差异（例如停诊后 agent 是否先读了再动手）。
- **P7 题目（种子 390/391、392/393）不在开发种子里，这批没有覆盖。**

## 5. 客户剧本遵守度抽样

`analysis/a9/customer_sample.json` 已按模板分层抽出 100 条客户发言，每条带剧本目标和客户的回复。**我还没有读，也没有判断遵守率。** 这需要人读或让另一个模型判。

## 6. 值得注意的基础设施问题

- 批次里有 4996 次 HTTP 429（限流），都被自动重试吃掉了，另有 1 次超时。`invalid_calls` 共 17，占 11747 次模型调用的 0.14%。
- 第一次在 zju-46 启动时，我从 PowerShell 传过去的 key 前面多了几个看不见的字节，导致 12 个任务因为认证失败而重试，没写结果，也没影响数据。
- 12 路并发在这个网关上会触发较多 429，补跑时可考虑降到 8。

## 7. 还差什么才能算 A9 完成

1. 网关上游的 Dashscope key 恢复，补跑 103 个任务（用同一条命令续跑）。
2. 读低通过率模板的轨迹，判断是评分严还是 agent 违规。
3. 读客户抽样 100 条。
4. 补查停诊/爽约/返工的改动是否生效；P7 单独跑。

**A10 冻结等这些做完再做。**
