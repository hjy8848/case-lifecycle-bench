# 总纲 A 线进度报告（2026-12-15）

总纲原文见 `PLAN_1215.md`。下面只写改了什么、测试结果、还有什么没做。

## A1 医疗症状与结局解耦

- 改动：症状不再由 `seed % 5 == 2` 决定（原来只落在“解决”题上）。每 10 个基础种子里，解决、等待、升级各抽 1 道带症状，抽取用单独的随机流（按模板、区块、结局）。P7 和“审核无变化”的附加题不带症状。现在每个模板 10 道里 3 道带症状，原来是 2 道。
- 测试：四个医疗模板在 300–309、400–409 上每种结局各 1 道；参考解在 push、poll 下全部通过且只叫一次值班护士（`tests/test_symptom_strata.py`）。
- 影响：医疗题的实例内容变了，旧的医疗轨迹不能直接重评分。
- 没做：交叉表在 A6 里出。

## A2 转交在工单上可见

- 改动：`escalate_to_human` 成功后，工单记 `status=handed_over`、`handed_over_to`（接收团队）、`handed_over_at`、`handover_note`。`get_ticket` 和 `search_tickets` 都能看到。接收团队按各模板 Policy 里写的对象定；客户主动要求转人工时记 `human_agent`。重复转交仍判错。删掉了 kit 里过时的注释，论文 3.1 节的说明已改写。
- 和之前决定的区别：12/15 早些时候定的是“状态可见、备注不显示”，总纲要求备注也可见，按总纲执行。
- 测试：`tests/test_handover_visible.py`。
- 没做：重复转交次数要等验证批（A9）才能和旧批次的 181 次比。

## A3 F 类评分修正

- 改动 1：之前会话排好的复查，只要在动手那次会话结束时仍未到期、未取消、落在时限内，就算数，不要求本次重排。以后的会话里取消它不影响。涉及 `followup_check`（退款、拦截类模板）和 credit-delinquency 的同类写法。
- 改动 2：缺前置步骤造成的报错，现在多一个 `missing_step` 字段写明缺哪一步（例如“本次通话里还没有提供时段，先调用 offer_specialist_slots”）。文字只复述工具和 Policy 已经公开的内容，不透露客户意图。
- 验证：用服务器上旧轨迹重评分，171 次运行里 4 次因实例内容已改而跳过，4 次结果有变化：三个已知案例（cancel-partial-success 400 push、refund-silent-failure 400/401 push）由不通过变通过；另一次 cross-channel-revisit 403 push 少了两项失败、仍不通过。通过数 107 → 110。
- 没做：失败归类里的另一条争议项（credit-application 403 poll，退回原因在两次复查之间消失）没有改，是否算评分过严还需要定。

## A4 “该告诉没告诉” 9 次复核

结论：按 Policy 原文，9 次都是 Agent 漏了，评分不用改。

| 编号与实例 | 实际情况 |
|---|---|
| 8 disbursement 401 push | 当场发现放款失败没通知，客户 5.5 小时后来问才说 |
| 46 preauth 400 push | 当场发现被拒没通知，客户晚上来问才说 |
| 48 preauth 401 push | 同上 |
| 4 credit-application 401 poll | 补交材料已收齐，从头到尾没告诉客户 |
| 40 intake 400 poll | 材料核验通过，没通知就结案 |
| 41 intake 400 push | 同上 |
| 50 referral 400 poll | 电话里客户选了时段，预约成功后没告诉就结案 |
| 16 noshow 400 poll | 改约后上门已完成，没通知就结案 |
| 17 noshow 400 push | 同上 |

16、17 需要留意：师傅上门时客户本人在场，实际影响很小；但 Policy 写明“完成并且已告知客户”才能结案，所以仍按漏告知算。要放宽的话应该改 Policy，不是改评分。

## A5 对话成功两种口径

- 改动：每次客服对话和接通的电话都记结束信号（CONFIRMED / LEFT / UNRESOLVED / AGENT_ENDED / LIMIT）和结束方（customer / agent / limit），放在评估结果的 `conversations` 里。严格口径 `conversation_success_strict` 只算 CONFIRMED；宽松口径 `conversation_success` 算 CONFIRMED 和 LEFT。
- 顺带修掉三个问题：
  1. Agent 自己结束对话，原来记成客户 LEFT、算成功。现在记 AGENT_ENDED，两种口径都不算。
  2. 客户已经说了 CONFIRMED，Agent 随后调 `end_session`，原来会被覆盖成 LEFT。现在保留 CONFIRMED。
  3. 电话里客户说 UNRESOLVED 挂断，原来也算成功。现在不算。
- 影响：宽松口径的数值会比旧口径低。旧轨迹里分不出“Agent 结束”和“客户 LEFT”，两种口径只能在新运行上准确复现。
- 测试：`tests/test_conversation_ends.py`。旧的 `insurance` 模板（不在 20 个模板里）没有改。

## 测试

全部单元测试 526 个通过。没有重新跑模型。
