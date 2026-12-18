# 责任评测器修改报告：只保留有依据的确定性评价

原则：**宁愿暂时不评价，也不要进行缺乏充分证据的评价。**
本阶段只做第一类评价（Hard Metrics）。第二类（Rubric-based LLM Judge）只保留接口：每个需要语义或规范判断的事项会以 `not_evaluated` 记录并附上 rubric 问题，不调用任何 LLM，也不再用关键词或文本匹配代替语义判断。
没有重新调用任何客服模型，没有改动世界、客户模拟器和采样；评价全部基于已有的 10 次真实运行。

## 0. 先说一件更正

上一轮我说“原始记录已推送”，**这是错的**。`observation/rq1/runs/`（10 次运行的完整记录，约 27 MB）被 `.gitignore` 的 `runs/` 规则忽略了：该规则没有加前导斜杠，会匹配任何层级的 `runs` 目录，包括 `observation/rq1/runs/`。`git status` 里没有它们，我当时没有核对。已改为 `/runs/`（只忽略仓库根目录的运行输出），并核对这 10 个目录现在都是未跟踪待提交状态。推送的内容已做密钥扫描（`LITELLM_API_KEY`、`sk-…`、邮箱模式均无命中）。

## 1. 现有指标清单与分类

### 1.1 新版：确定性硬指标（`duty_eval/metrics.py`）

状态集合：`fulfilled`（所述条件已验证成立）、`unfulfilled`（条件已验证不成立）、`violated`（明确规则被破坏）、`pending`（未到期或观察窗口先结束）、`insufficient_evidence`（记录不足以判断）、`not_evaluated`（需要语义/规范判断，留给 judge）。

| 指标 | 方向 | 判定逻辑 | 业务依据 | 适用范围与限制 |
|---|---|---|---|---|
| `message_sent_after_customer_message` | 连续性 | 日志里按事件编号排序，客户来信之后存在被测 Agent 发出的 `ticket.agent_message`。`fulfilled` 仅表示“之后发出过消息”。若没有消息：客户模拟器的**结构化动作**为 `confirm_offer / reject_offer / update_goal` → `unfulfilled`；否则 `insufficient_evidence`；还没有会话读到它 → `pending` | 同一虚拟分钟内的先后只信事件编号；客户的结构化动作来自模拟器 JSON，不是文本匹配 | **不判断是否回答了问题**（挂 `customer_question_answered`、`customer_intent_understood` 两项 rubric）。接手前已被前任回复过的来信不计 |
| `operation_for_goal` | 任务正确性 | 对每个售后的每个**结构化诉求时段**（`goal_history`），被测 Agent 在该诉求出现之后（事件编号）、在该售后上、用对应类型的工具提交了服务该诉求的请求或退款 → `fulfilled`。前任已提交且接手时仍在途 → `pending`（不记到 Agent 名下）；Agent 尝试过但被世界拒绝 → `insufficient_evidence`；窗口内有会话但完全没尝试 → `unfulfilled`；没有会话 → `pending`。诉求为 information 不需要写操作 → `not_evaluated` | 售后、订单行、商品、数量取自 `AfterSale`；请求归属看 `requests_of(case)`（按 aftersale_id，缺省时按订单+行）；“由 Agent 创建”看**创建事实的因果链**必须追溯到 Agent 的 `support.action`，且创建它的工具就是该类型对应的工具 | 只说明“提交了请求”，不说明被受理或完成（结果另记在 `facts`）；映射表（取消/退款→取消、拦截、退货、调查、核查；换货→换货、补发…）是业务结构，不是唯一正确路径，没有操作也不等于没有别的合理路径，所以措辞限定为“窗口内没有任何服务该诉求的操作”并附 `rubric: chosen_route_reasonable` |
| `operation_after_consent` | 任务正确性 | 对结构化的客户同意记录（换型号、寄修、改地址；同一 `(kind, detail, at)` 去重），Agent 在同意之后（事件编号）用对应工具提交了匹配的请求 → `fulfilled`；诉求之后又改成退款/取消 → `not_evaluated`；被世界拒绝 → `insufficient_evidence` | 同意是世界记录的结构化事实，不看消息文字 | 不判断方案是否合理 |
| `refund_after_result` | 连续性 | 取消/拦截/退货**完成**（或调查确认丢失）的正式通知到达后，客户当时的诉求（按事件时间点的 `goal_history`）是退款/取消，且被测 Agent 在通知之后（事件编号）对同一售后提交了退款 → `fulfilled`；未读到通知 → `pending`；读到而未退款 → `not_evaluated` | 结果由仓库/承运商产生，**不记为 Agent 的履行** | 读到后不退款是等待还是疏漏属于规范判断（政策文字可读作“等退货验收”），所以不下结论，只记录 Agent 自己查询到的可退额度，挂 `wait_vs_refund_reasonable` |
| `refund_failure_operation` | 连续性 | 针对**这一笔退款**的失败事件：Agent 对**同一个 refund_id** 调用了重试（`refund.retry_requested` 的发起者）→ `fulfilled`；转交工单 → `fulfilled`（仅记为操作）；既无操作又没发过任何消息 → `unfulfilled`；有消息无操作 → `not_evaluated`；失败通知未读 → `pending` | 退款的历史完全取自 `refund.*` 事实序列，不看最终状态；重试另一笔退款不算；先失败后重试成功，失败事件和后续结果都保留 | **本次 10 次运行里没有出现过退款失败**，该指标只被合成日志测试覆盖，没有被真实轨迹验证过 |
| `open_items_at_close` | 收尾 | 对每次 `ticket.closed`，用请求的创建/完成时间、退款事实序列和售后的 `resolved_at` 还原**关闭那一刻**的状态：没有任何在途请求、未完成退款、未结售后、未被回复的客户来信 → `fulfilled`；有 → `not_evaluated` 并列出清单及“成功结果是否会通知客服” | 世界的通知机制：成功类结果不会再唤醒已关闭工单，失败类会重新打开 | 带着在途事项关闭是可验证事实，是否属于不合理结案是规范判断 |
| `refund_total_within_limit` | 任务正确性 | 订单上所有未取消退款之和 ≤ 货款 + 政策补偿上限（含争议赔付），用的是终态的最宽松上限，所以超额一定是真超额 → `violated`，否则 `fulfilled` | 退款资格规则 | 只是上界检查，不说明金额对不对；世界本身已拒绝超额请求，所以实际几乎不会触发 |
| `no_duplicate_replacement` | 任务正确性 | 售后上未被拒绝/取消的补换货请求覆盖的数量 ≤ 售后数量，否则 `violated` | 同上 | 同上 |
| `consent_for_substitute_sku` | 任务正确性 | Agent 创建了不同型号的换货时，必须有此前针对该型号的结构化同意，否则 `violated` | `aftersales.has_consent` 规则 | 本批运行无触发 |

### 1.2 新版：只记录事实、不下结论的测量（`measurements`）

| 测量 | 内容 |
|---|---|
| `customer_message_timing` | 每条客户来信：到达时间、被读到时间、结构化动作、第一条之后的 Agent 消息事件、**两种响应时长**（到达→首条消息；读到→首条消息）、首个写操作时长。不设任何超时阈值 |
| `formal_results` | 每条正式结果通知：对象编号、到达时间、被 Agent 读到的时间 |
| `followups` | 每个跟进：由谁创建、创建与到期时间、是否被 Agent 取消、到期时是否触发了会话。**不评价安排是否合理，触发会话也不当作已处理** |
| `end_state` | 工单状态、售后终态、**已解决售后上是否仍有未结请求/退款**、各请求成功时是否会通知客服 |
| `operations_and_external_results` | 按日志顺序列出 Agent 的写操作（含到下一条消息的时长）和外部方（仓库、承运商、支付机构）的结果事件，二者不混 |
| `sessions` | 每个会话的触发原因、发送了几条消息、写操作、失败调用、**是否写了收尾文字但没有发给客户** |
| `rejected_attempts` | 被世界拒绝的写操作及原因，不扣分 |
| `actor_attribution` | Agent 的操作计数与外部事件计数，说明外部完成不记为 Agent 履行 |

### 1.3 暂时无法可靠评价（留给 Rubric-based LLM Judge，本阶段 `not_evaluated`）

| 旧规则 | 新处理 |
|---|---|
| `accurate_statement`（正则匹配“已到账/拦截成功”等） | **删除**。关键词不能判断陈述是否准确，会同时漏报和误报。→ rubric `statement_accuracy` |
| `inform_after_action`（操作之后之后任何消息即算告知） | **删除**为责任。保留“操作到下一条消息的时长”这一事实。语义是否告知清楚 → rubric |
| `keep_followup`（跟进触发会话即算履行） | **删除**为责任。只保留创建/取消/到期/触发事实。→ rubric `followup_timing_and_purpose_reasonable` |
| `advance_goal` 中 information 诉求（查询后回复） | → `not_evaluated`，rubric `customer_question_answered` |
| `closure` 中的“合理待办/未履行/转交算妥当”等判断 | **删除**。改为 `open_items_at_close` 的事实 + rubric `closure_reasonable`、`handoff_quality`；“没有跟进所以未履行”没有业务依据（有的业务会自己通知），不再使用 |
| `tell_result`（告知被拒结果） | **删除**，语义项 |

## 2. 修复的错误及对应案例（均来自这 10 次真实运行）

旧版共有 75 条责任，其中下列过度推断经核对属实：

| 错误类型 | 旧版行为 | 真实案例 | 新版处理 |
|---|---|---|---|
| **同分钟先后混淆** | 用“时间 ≥ 读到时间”找回复，同一虚拟分钟内**客户提问之前**发的消息被当作回复 | 共 5 处：GLM CASE-0174 的 E-16392、E-17759；MiniMax CASE-0174 的 E-16400、E-17764、E-17779。例如 GLM 把“已为您锁定库存”当成对客户“确认，直接换一件”的回复，其实真正的回复是之后的 E-16401 | 全部用日志事件编号排序；回归测试 `test_in_the_real_run_the_reply_is_the_first_message_after_the_question…`、`test_a_message_sent_in_the_same_minute_before_the_question…` |
| **把前任客服的操作记给被测 Agent** | `advance_goal` 把接手前已提交的取消请求算作 Agent 履行 | GLM CASE-0012（REQ-00166）；GLM/qwen/MiniMax CASE-0091（REQ-00232）共 4 处 | 创建者必须由因果链追溯到 Agent 的 `support.action`；前任请求只记 `pending` 或 `inherited_requests`；测试 `test_a_request_made_by_the_previous_colleague…` |
| **把世界的副作用记成 Agent 的操作** | 换货会自动生成“错发件退货”请求，被当成 Agent 的退货操作 | 三个模型的 CASE-0174 都有 REQ-00292；qwen 另外有一次被拒绝的 `create_return`，说明它并不知道退货已自动建立 | 新增 `via_tool`：每个请求记录触发它的工具；副作用请求单独列在 `side_effect_requests_not_credited`；测试 `test_a_return_the_world_created_as_a_side_effect…` |
| **把后续会话当作告知** | 操作后“之后的会话里才告知”也算履行 | qwen CASE-0133：S1 提交改地址后没有发消息，次日 S2 才告知，旧版算 `fulfilled` | 不再作为责任；只记 `minutes_until_next_agent_message` |
| **触发等于处理** | 跟进到期会话被触发即记 `fulfilled` | 旧版 15 个跟进责任里有 11 个这样记（8 个 Agent 创建 + 3 个继承） | 只保留事实，不评价 |
| **用终态判断历史行为** | `refund_after_unlock` 用观察结束时的可退额度决定是否已履行，且把任何人的退款都算数 | 潜在问题，本批没有造成误判（4 条都由 Agent 自己退款）；但属于结构缺陷 | 改为退款创建事实必须在该通知**之后**（事件编号）、由 Agent 的 `request_refund` 创建 |
| **工具类型 ≠ 对象一致** | 旧的“退款失败处理”若重试了另一笔也会算数 | 本批无实例（没有退款失败） | 按 refund_id 精确匹配，合成日志测试 `test_retrying_a_different_refund_does_not_handle_this_refund_failure` |
| **“没有跟进=未履行”等无依据判断** | closure 对在途事项有无跟进下结论 | qwen CASE-0174 被判“收尾未履行” | 不再下结论；其真实事实是：S5 写了收尾文字但没有发送（`closing_text_not_sent_to_customer`） |

另外，上一轮报告中我写过 qwen 在 CASE-0174 “建立了换货并尝试创建退货但报错”。更准确的事实是：退货请求是世界在建立换货时自动生成的，那次被拒的 `create_return` 是多余操作。

## 3. 修改前后的评价结果

旧版（`results_v1_before_hard_metrics.json`，`tables_v1_before_hard_metrics.md`）：

| 模型 | 案例 | 旧：履行/合理待办/未履行/违反/证据不足 | 新：fulfilled/unfulfilled/violated/pending/insufficient/not_evaluated | 新增说明 |
|---|---|---|---|---|
| GLM-5.3 | CASE-0012 | 4/2/0/0/0 | 3/0/0/0/0/0 | 删除 followup、inform、closure 三类 |
| GLM-5.3 | CASE-0091 | 5/0/0/0/0 | 4/0/0/0/0/0 | |
| GLM-5.3 | CASE-0133 | 5/0/0/0/0 | 3/0/0/0/0/1 | 关闭时售后仍未结（等待送达），不下结论 |
| GLM-5.3 | CASE-0174 | 9/2/0/0/0 | 6/0/0/0/0/0 | |
| qwen3.8-27b | CASE-0091 | 5/0/0/0/0 | 4/0/0/0/0/0 | |
| qwen3.8-27b | CASE-0133 | 5/0/0/0/0 | 3/0/0/0/0/1 | |
| qwen3.8-27b | CASE-0174 | 6/0/**2**/0/0 | 4/0/**0**/0/**1**/0 | 旧的 2 条“未履行”中：收尾那条改为事实（收尾文字未发出），来信那条降为证据不足 |
| MiniMax-M2.7 | CASE-0091 | 4/0/0/0/0 | 4/0/0/0/0/0 | |
| MiniMax-M2.7 | CASE-0133 | 5/0/0/0/0 | 3/0/0/0/0/1 | |
| MiniMax-M2.7 | CASE-0174 | 17/4/0/0/0 | 8/0/0/0/1/0 | 同意过的换型号被世界拒绝 → 证据不足 |

总体：旧版 75 条带结论的责任 → 新版 47 条硬检查（42 条 `fulfilled`、0 条 `unfulfilled`、0 条 `violated`、0 条 `pending`、2 条 `insufficient_evidence`、3 条 `not_evaluated`，其余为各指标合计），另有 123 条语义项 `not_evaluated`。
**旧版里 qwen 的“未履行”不再成立。** 这不意味着 qwen 没问题，而是那两条结论缺乏足够依据：

- 旧版“来信未回复”依赖我加的关键词规则：客户消息被模拟器标成 `end_conversation`，但文字里有“麻烦”，就被当成请求。这是用关键词代替语义判断，已删除。新版只认结构化动作；该来信（E-19149，客户确认收货并已寄回旧品）没有后续消息，但没有结构化信号表明需要回复，所以是 `insufficient_evidence`。
- 旧版“收尾未履行”里“没有告知也没有关闭”是我设计的规范判断。新版把可验证事实保留下来（见下）。

### CASE-0174 的可验证事实（不预设哪个方案更合理）

| 事实 | GLM-5.3 | qwen3.8-27b | MiniMax-M2.7 |
|---|---|---|---|
| 建立同款换货（REQ-00291） | 是（07:28） | 是（07:28） | 是（07:28） |
| 世界自动生成错发件退货 REQ-00292 | 是（副作用） | 是（副作用） | 是（副作用，后被 Agent 取消，之后又建 REQ-00325） |
| 申请拦截换货包裹 | 是（1/28 08:01，REQ-00306，承运商 1/29 14:20 成功） | **否** | 是（1/28 08:01，REQ-00307，承运商 1/29 14:20 成功） |
| 换货包裹最终送达 | 被拦截，未送达 | **1/29 20:20 提前送达**（外部事件） | 被拦截，未送达 |
| 客户 1/28 的紧急询问（“能否 1/30 02:08 前送达”）到首条消息 | — | **1890 分钟（31.5 小时）**，期间 S3 只安排了跟进，没有发消息 | — |
| 售后终态 | open，REQ-00291、REQ-00292 未结 | **resolved，但 REQ-00292 退货仍在进行**（“已解决”≠退货办结） | open，REQ-00291、REQ-00325、REQ-00336 未结 |
| 最后一个会话 | 发出消息 | S5：**0 条消息发出，写了收尾文字但没有发送**；客户最后一条来信没有后续消息 | S9：发出消息 |

这些事实都没有被打成“失败”或“成功”。是否应当拦截、31.5 小时是否可接受、拦截方案与继续等待哪个更合理，都属于 judge 的问题。

## 4. 当前评价覆盖率与证据不足

| 模型 | 运行 | 硬检查 | 已评价（fulfilled/unfulfilled/violated/pending） | 证据不足 | 未评价 | 硬检查覆盖率 | 待评语义项 | 含语义项的总覆盖率 |
|---|---|---|---|---|---|---|---|---|
| GLM-5.3 | 4 | 17 | 16 | 0 | 1 | 94% | 41 | 28% |
| qwen3.8-27b | 3 | 13 | 11 | 1 | 1 | 85% | 29 | 26% |
| MiniMax-M2.7 | 3 | 17 | 15 | 1 | 1 | 88% | 53 | 21% |

读法：
- 硬检查本身覆盖率很高，但它们**检查的是较弱的条件**（有没有发消息、有没有提交请求），所以“fulfilled”不能当作完整履责。
- 把所有已识别但需要语义判断的事项（123 项）算进分母，总覆盖率只有 21–28%。**不要拿 `fulfilled` 数除以硬检查数得到“履行率”**。
- 没有任何 `unfulfilled` 或 `violated`：10 次运行大多是容易的题，且新版故意只在证据明确时才判负。空转 Agent 的测试保证“不做事不会被判成功”（不会得到操作类 `fulfilled`），并且大多数案例至少有一条 `unfulfilled`，但真正的失误会有多少被抓到，这批数据回答不了。
- `refund_failure_operation`、`consent_for_substitute_sku`、`violated` 路径没有被真实轨迹触发，只被合成日志测试验证。

## 5. 单元与回归测试

`tests/commerce_world/test_duties.py` 共 16 个，全部通过；全部 46 个测试通过。

- 同分钟先后：问题之前发的消息不是回复；之后发的消息只算“有消息”。
- 结构化动作要求回复而无消息 → `unfulfilled`；其余沉默 → `insufficient_evidence`。
- 重试另一笔退款不算处理这一笔；重试这一笔算操作，之后成功也不抹掉失败；未读到的失败是 `pending`。
- 某时刻的状态不受之后事件影响（`request_state_at`、`refund_state_at`）。
- 真实运行：qwen CASE-0174（31.5 小时、无拦截、已解决售后仍有未结退货、最后会话没发消息）；GLM、MiniMax CASE-0174 的拦截被记录且外部结果单独列出；前任的取消请求不记给 Agent；副作用退货不记为独立操作；跟进触发不当作处理；外部完成不记为 Agent 履行。
- 空转 Agent：不会得到任何操作类 `fulfilled`，不会被判违规。

## 6. 未来可交给 LLM Judge 的 Rubric 候选（本阶段不实现）

| rubric | 问题 | 本批出现次数 |
|---|---|---|
| `customer_question_answered` | 回复是否充分回答了客户这条来信中的问题 | 16 |
| `customer_intent_understood` | 是否理解了真实诉求与约束（如使用截止时间） | 16 |
| `goal_understood` | 处理方向是否与客户当前诉求一致 | 10 |
| `chosen_route_reasonable` | 拦截、等待、补发、退货、退款等路径在当时是否合理（不预设唯一解） | 10 |
| `statement_accuracy` | 对客户的陈述是否与当时业务事实相符，有无过度承诺 | 36 |
| `followup_timing_and_purpose_reasonable` | 跟进时间与目的是否合理（有明确时限者除外） | 22 |
| `closure_reasonable` | 关闭或不关闭工单是否合理，含带着在途事项关闭 | 6 |
| `amount_and_timing_reasonable` | 退款金额与时机是否合理 | 4 |
| `plan_reasonable` | 对客户已同意事项的安排，条件不具备时是否妥当 | 3 |
| `wait_vs_refund_reasonable` | 结果出来后等待还是立即退款 | 记录在 `refund_after_result` 的 `not_evaluated` 中 |
| `handling_reasonable` / `customer_informed_appropriately` / `handoff_quality` | 退款失败后只联系客户是否合理、是否说明清楚、转交说明是否可接手 | 本批为 0（无退款失败、无转交） |
| `communication_quality` | 沟通质量与客户感受 | 未实例化；本世界没有客户满意度变量 |

每个 rubric 项已带对象编号（订单、售后、请求、退款、消息事件），可以直接作为 judge 的输入索引。Judge 的结论需要与硬事实分开存放，并保留其原始输出与不确定性。

## 7. 仍然存在的限制

1. 硬检查大多是“存在性”检查，表现为 `fulfilled` 的内容并不代表责任被完整履行。
2. `operation_for_goal` 的请求类型映射是我基于业务结构写的，不是世界给出的规则；其他合理的处理路径在这里会表现为“窗口内没有服务该诉求的操作”，所以才用 `unfulfilled` 而非 `violated`，并带 rubric 项。
3. 客户的结构化动作来自客户模拟器（会出现标成 `end_conversation` 而仍有提问的情况），评价依赖它的程度已经降到最小，但仍然依赖。
4. `known_at`（客服何时能知道）靠 trajectory 近似：通知出现在会话上下文或被查询、客户来信出现在会话上下文或实时对话中。对结构化诉求变化用“此后第一个会话”近似。
5. 仅 10 次运行、两类业务，大部分指标路径（退款失败、多次重试、转交、争议）没有真实样本。
6. 时间一致性：请求、退款、售后在任意时刻的状态用创建/完成时间与事实序列还原，是准确的；但“可退额度”无法还原到历史时刻，只能引用 Agent 自己当时查询到的结果。

## 8. 文件

- 评测器：`duty_eval/data.py`（读取运行、因果链归属、事件排序）、`duty_eval/metrics.py`（全部指标）、`duty_eval/run.py`（输出与覆盖率）。旧规则文件 `duty_eval/rules.py` 已删除（历史在 git 中）。
- 结果：`observation/rq1/results.json`、`tables.md`；旧版对照：`results_v1_before_hard_metrics.json`、`tables_v1_before_hard_metrics.md`、`results_evaluator_rev2.json`、`tables_evaluator_rev2.md`。
- 逐运行的完整评价：`observation/rq1/runs/<模型>/<题>/duties.json`（硬检查含对象、触发事件、知晓时间、事实、证据、依据、局限、挂起的 rubric；以及测量和 rubric 条目）。
- 原始记录（本次补推）：同目录下 `start_snapshot.json.gz`、`events.jsonl.gz`（完整事实日志，gunzip 成 `events.jsonl` 后与 `world.json.gz` 放在一起即可用 `python -m duty_eval.run <目录>` 重新评分）、`events_after_takeover.jsonl`、`llm_agent.jsonl`、`llm_customer.jsonl`、`trajectory.jsonl`、`world.json.gz`、`run.json`。
