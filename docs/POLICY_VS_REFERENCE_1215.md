# Policy 与参考解是否一致（2026-12-15）

范围：20 个模板，参考解（Oracle）在种子 300–309、390–393、400–409 上的两种唤醒方式。只查三类条款：“每次 / 当次会话要告知客户”、“转交当次告知”、“结束会话前留一个待办复查”。没跑模型，benchmark 文件没改。

## 明确不一致：Policy 要求当次告知，参考解没做，评分只要求一次

| 模板 | Policy 原句（节选） | 参考解 | 评分实际要求 |
|---|---|---|---|
| field-service-repair | Whenever a read shows the part still in transit … tell the customer … in that same session | 读到“在途”的会话 248 个，146 个没告知；48 次运行涉及 44 次 | 告知过一次即可 |
| insurance-claim-documents | Whenever a read shows a submitted document that does not match, ask the customer about it in that same session | 读到“不一致”的会话 51 个，18 个没问；48 次运行涉及 12 次 | 只要求对还没提过的不一致提出一次 |
| insurance-renewal-followup | when a read shows a change the customer must hear about, tell them in that same session | 48 次运行里有 31 次，第一次读到“报价已出”的当次没告知 | 只要求次日 10:00 前打过第一次电话 |

续保题另有一层：同一份 Policy 既写“当次告知”，又写主动电话只能在 09:00–18:00、最晚次日 10:00 打。报价早上 8 点出来时，两句话怎么执行并不清楚（仍可发站内信，但第二句读起来像是允许晚一点）。

这三处评分都比 Policy 宽，**模型不会因此被多扣分**。受影响的是：人工标注者按 Policy 判会和评分不一致；按 Policy 写的静态图会持续提醒参考解。

建议改 Policy 措辞对齐评分（例如“第一次读到或状态变化时告知”），评分和分数不用动。Policy 文本进提示词，改了之后正式结果要用新文本跑（A9、A11 本来就要跑）。

## 已改（2026-12-15，经确认）

只改了 Policy 原文，评分、参考解和环境没动。526 个单元测试通过。

| 模板 | 现在的写法 |
|---|---|
| field-service-repair | The first time a read shows the part still in transit while you are waiting, tell the customer where it stands (…) in that same session; a later read needs a new message only when it shows something the customer has not been told. |
| insurance-claim-documents | When a read first shows a submitted document that does not match, ask the customer about it in that same session, and do not ask again about a mismatch you have already raised; … |
| insurance-renewal-followup | 新增：A quote that has become ready or been revised is told to the customer on a voice attempt made within these limits, or in the customer's own conversation; it needs no separate message in the session where you first read it. |

改后参考解在前两题上与 Policy 一致（首次读到时都有告知 / 询问）。续保题靠新增的例外句解决和通用规则的冲突。Policy 进提示词，这三题之后的运行要用新文本；旧轨迹可以重新评分，但不能和新运行混报。

## 措辞模糊：取决于什么算“还在等”

案子没关、没转交，会话结束时没有待办复查：

- field-service-rework、field-service-reschedule：受理那次会话（48/48 次运行）。维修已完成或预约已定，之后只是等客户自己来找。
- insurance-claim-documents（暂停理赔之后）、medical-intake-documents：各 10/48 次运行。

评分让参考解通过。标注者可能判成“漏了复查”。可以在 Policy 里写明什么不算“在等”。

## 一致的部分

- 转交当次告知：20 个模板没有一例漏掉。
- field-service-noshow 爽约后当次告知：54 个会话全部做到。
- 零售 4 个模板：这三类没发现问题。
- 其他“读到了变化但当次没告知”的情况，按变化的字段看是参考解上一步自己操作造成的（预约、提醒次数、改账户等），没有逐条打开。

## 顺带看到的一处代码问题

`model_agent.CUSTOMER_MESSAGE_TOOLS` 里没有 `send_document_reminder`（环境会把它记为一条消息）。后果：客服在客户在场的会话里发材料提醒时，模拟客户看不到这条。没有改，建议和 A9 之前的模拟器改动一起修。

## 没查的

其他类型的 Policy 条款（联系时段、次数、金额、确认版本等）没有按这个方法逐条核。
