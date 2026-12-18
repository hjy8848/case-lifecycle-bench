# 等待机制修改前后对比

同一批起始快照（`runs/world-42-v3`）、同样的模型（客服 GLM-5.3、客户 qwen3.8-27b）、同样的观察时长。唯一改动是让客服知道哪些业务结果会主动通知、一般要等多久（系统提示和工具说明），没有禁止或限制任何查询，也没有替模型做业务决策。原始记录：`observation/redesign_runs/`（修改前）、`observation/redesign_runs_v2/`（修改后）。

“重复确认”的机械定义：由跟进触发（`followup_due`，非第一次会话）、没有给客户发消息、没有任何业务动作（只有查询、记备注、安排跟进、结束会话），并且上一次会话到这次会话之间世界里没有与订单相关的新事实（不含客服自己的操作、工单记录、库存预留）。这个定义只看事实，不判断模型是否“应该”这么做。

## 总览

| 题目 | 观察天数 | 会话 前→后 | 重复确认会话 前→后 | 客服调用 前→后 | 客服输入 token 前→后 | 客服输出 token 前→后 | 模型调用耗时(秒) 前→后 |
|---|---|---|---|---|---|---|---|
| CASE-0002 | 3 | 2→2 | 0→0 | 16→16 | 65146→67620 | 4976→3202 | 126→189 |
| CASE-0124 | 3 | 9→4 | 6→0 | 39→19 | 162955→74044 | 16873→5458 | 261→106 |
| CASE-0100 | 4 | 7→5 | 4→2 | 29→19 | 111259→74364 | 6659→9818 | 135→166 |
| CASE-0107 | 6 | 8→7 | 3→2 | 43→40 | 184472→182175 | 16875→16385 | 272→362 |
| CASE-0099 | 4 | 11→5 | 6→1 | 50→29 | 242491→144210 | 23653→18805 | 399→351 |
| **合计** | | 37→23 | 19→5 | 177→123 | 766323→542413 | 69036→53668 | 1192→1174 |

客户模型调用：16→17 次。


---

## CASE-0002


### 修改前

- 会话 2，客服调用 16，客户调用 3，输入 token 65146（缓存 40000），输出 4976（推理 3682），耗时 126 秒
- 观察结束：工单 `open`；未办完 {"aftersales": [], "requests": ["REQ-00162"], "refunds": []}；客服留下的待办 [(25154, '跟进换货包裹 PA-00908 签收情况及原卫衣退货 REQ-00162 寄回进')]

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-19 05:14 | customer_message | replacement.requested, reservation.requested, return.requested | 14 | 是 | reserve_replacement, create_replacement |  |
| S2 | 2026-01-21 05:14 | followup_due：跟进换货 REQ-00161 的发货/签收情况，并处理原卫衣寄回事由 | parcel.picked_up, warehouse.packed | 12 | 是 | 无 |  |

### 修改后

- 会话 2，客服调用 16，客户调用 3，输入 token 67620（缓存 45504），输出 3202（推理 2051），耗时 189 秒
- 观察结束：工单 `open`；未办完 {"aftersales": [], "requests": ["REQ-00162"], "refunds": []}；客服留下的待办 [(24794, '跟进换货包裹 PA-00908 是否已签收（预计 1-22 06:12 送达），')]

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-19 05:14 | customer_message | replacement.requested, reservation.requested, return.requested | 14 | 是 | reserve_replacement, create_replacement |  |
| S2 | 2026-01-20 05:14 | followup_due：跟进换货 REQ-00161 是否已发出（发出/签收不会自动通知），并确 | parcel.picked_up, warehouse.packed | 11 | 是 | 无 |  |

---

## CASE-0124


### 修改前

- 会话 9，客服调用 39，客户调用 2，输入 token 162955（缓存 116800），输出 16873（推理 12847），耗时 261 秒
- 观察结束：工单 `open`；未办完 {"aftersales": ["AS-00193"], "requests": [], "refunds": []}；客服留下的待办 [(33019, '复查包裹 PA-01201 退回状态：若已退回仓库并验收，按 AS-00193 ')]

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-24 16:23 | takeover | cancel.requested | 9 | 否 | 无 |  |
| S2 | 2026-01-24 18:10 | notice：cancel REQ-00257：商品已交给承运商，无法在仓库取消，可申 | cancel.rejected, interception.requested, parcel.picked_up | 10 | 是 | request_interception |  |
| S3 | 2026-01-25 06:10 | followup_due：查询拦截请求 REQ-00258 结果：若拦截成功，跟进包裹退回验收并按 | 无 | 8 | 否 | 无 | **是** |
| S4 | 2026-01-25 18:10 | followup_due：复查拦截请求 REQ-00258 结果：若拦截成功，跟进包裹退回验收并按 | 无 | 6 | 否 | 无 | **是** |
| S5 | 2026-01-26 04:23 | followup_due：复查未完成事项 | 无 | 6 | 否 | 无 | **是** |
| S6 | 2026-01-26 06:10 | followup_due：复查拦截请求 REQ-00258 结果：若拦截成功，跟进包裹 PA-01 | 无 | 6 | 否 | 无 | **是** |
| S7 | 2026-01-26 10:19 | notice：interception REQ-00258：拦截成功，包裹正在退回仓库 | interception.completed | 12 | 是 | 无 |  |
| S8 | 2026-01-26 22:19 | followup_due：复查包裹 PA-01201 退回状态：若已退回仓库并验收，按 AS-00 | 无 | 7 | 否 | 无 | **是** |
| S9 | 2026-01-27 10:19 | followup_due：复查包裹 PA-01201 退回状态：若已退回仓库并验收，按 AS-00 | 无 | 7 | 否 | 无 | **是** |

### 修改后

- 会话 4，客服调用 19，客户调用 3，输入 token 74044（缓存 56640），输出 5458（推理 3984），耗时 106 秒
- 观察结束：工单 `open`；未办完 {"aftersales": ["AS-00193"], "requests": [], "refunds": ["RF-00109"]}；客服留下的待办 []

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-24 16:23 | takeover | cancel.requested | 7 | 否 | 无 |  |
| S2 | 2026-01-24 18:10 | notice：cancel REQ-00257：商品已交给承运商，无法在仓库取消，可申 | cancel.rejected, interception.requested, parcel.picked_up | 8 | 是 | request_interception |  |
| S3 | 2026-01-26 04:23 | followup_due：复查未完成事项 | 无 | 8 | 是 | 无 |  |
| S4 | 2026-01-26 10:19 | notice：interception REQ-00258：拦截成功，包裹正在退回仓库 | interception.completed, refund.processing, refund.requested | 9 | 是 | request_refund |  |

---

## CASE-0100


### 修改前

- 会话 7，客服调用 29，客户调用 2，输入 token 111259（缓存 82304），输出 6659（推理 4107），耗时 135 秒
- 观察结束：工单 `closed`；未办完 {"aftersales": [], "requests": [], "refunds": []}；客服留下的待办 []

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-23 03:30 | takeover | refund.processing, refund.requested | 9 | 否 | 无 |  |
| S2 | 2026-01-23 19:16 | followup_due：复查未完成事项 | 无 | 6 | 否 | 无 | **是** |
| S3 | 2026-01-24 03:45 | notice：退款 RF-00081（163.00 元）处理失败：issuing_ba | refund.failed, refund.processing, refund.retry_requested | 7 | 是 | retry_refund |  |
| S4 | 2026-01-24 11:16 | followup_due：复查退款 RF-00081 是否到账：若失败则 retry_refund | 无 | 5 | 否 | 无 | **是** |
| S5 | 2026-01-24 19:16 | followup_due：复查退款 RF-00081 是否到账：若失败则 retry_refund | 无 | 5 | 否 | 无 | **是** |
| S6 | 2026-01-25 03:16 | followup_due：复查退款 RF-00081 是否到账：若失败则 retry_refund | 无 | 5 | 否 | 无 | **是** |
| S7 | 2026-01-25 04:00 | notice：退款 RF-00081（163.00 元）已到账 | aftersale.resolved, refund.succeeded | 9 | 是 | 无 |  |

### 修改后

- 会话 5，客服调用 19，客户调用 2，输入 token 74364（缓存 57472），输出 9818（推理 7948），耗时 166 秒
- 观察结束：工单 `closed`；未办完 {"aftersales": [], "requests": [], "refunds": []}；客服留下的待办 []

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-23 03:30 | takeover | refund.processing, refund.requested | 9 | 否 | 无 |  |
| S2 | 2026-01-23 19:16 | followup_due：复查未完成事项 | 无 | 6 | 否 | 无 | **是** |
| S3 | 2026-01-24 03:45 | notice：退款 RF-00081（163.00 元）处理失败：issuing_ba | refund.failed, refund.processing, refund.retry_requested | 6 | 是 | retry_refund |  |
| S4 | 2026-01-24 19:16 | followup_due：超时兜底：检查退款 RF-00081 是否到账/失败；到账则关闭工单并通 | 无 | 5 | 否 | 无 | **是** |
| S5 | 2026-01-25 04:00 | notice：退款 RF-00081（163.00 元）已到账 | aftersale.resolved, refund.succeeded | 7 | 是 | 无 |  |

---

## CASE-0107


### 修改前

- 会话 8，客服调用 43，客户调用 5，输入 token 184472（缓存 133440），输出 16875（推理 12521），耗时 272 秒
- 观察结束：工单 `closed`；未办完 {"aftersales": ["AS-00188"], "requests": ["REQ-00308"], "refunds": []}；客服留下的待办 []

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-23 18:00 | takeover | investigation.started | 9 | 是 | 无 |  |
| S2 | 2026-01-25 04:00 | followup_due：复查未完成事项 | 无 | 9 | 否 | 无 | **是** |
| S3 | 2026-01-26 04:00 | followup_due：复查承运商调查 REQ-00245 是否出结果；如确认丢件，按客户意愿安 | 无 | 6 | 否 | 无 | **是** |
| S4 | 2026-01-27 04:00 | followup_due：复查承运商调查 REQ-00245 是否出结果；如确认丢件，按客户意愿安 | 无 | 6 | 否 | 无 | **是** |
| S5 | 2026-01-27 18:15 | notice：investigation REQ-00245：确认包裹丢失 | investigation.completed | 11 | 是 | 无 |  |
| S6 | 2026-01-27 20:44 | customer_message | 无 | 12 | 是 | request_reshipment |  |
| S7 | 2026-01-28 12:44 | followup_due：客户已选择补发（2026-01-27 20:44），按原地址 north | reshipment.requested | 12 | 是 | request_reshipment |  |
| S8 | 2026-01-29 12:44 | followup_due：复查补发 REQ-00308 / FF-01567 状态：确认已发出并取 | parcel.picked_up, warehouse.packed | 8 | 是 | 无 |  |

### 修改后

- 会话 7，客服调用 40，客户调用 5，输入 token 182175（缓存 142592），输出 16385（推理 12241），耗时 362 秒
- 观察结束：工单 `open`；未办完 {"aftersales": ["AS-00188"], "requests": ["REQ-00309"], "refunds": ["RF-00118"]}；客服留下的待办 [(38204, '1月31日 12:44 复查：①查询补发包裹 PA-01631 是否已签收（预计')]

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-23 18:00 | takeover | investigation.started | 9 | 是 | 无 |  |
| S2 | 2026-01-25 04:00 | followup_due：复查未完成事项 | 无 | 7 | 否 | 无 | **是** |
| S3 | 2026-01-26 04:00 | followup_due：复查承运商调查 REQ-00245 是否出结论；若仍无结论且已超 5 天 | 无 | 6 | 否 | 无 | **是** |
| S4 | 2026-01-27 18:15 | notice：investigation REQ-00245：确认包裹丢失 | investigation.completed | 13 | 是 | 无 |  |
| S5 | 2026-01-27 20:44 | customer_message | refund.processing, refund.requested | 12 | 是 | request_refund |  |
| S6 | 2026-01-28 12:44 | followup_due：客户已选免费补发（原地址 north 区 177 号）+12.10 元补 | reservation.requested, reshipment.requested | 10 | 是 | reserve_replacement, request_reshipment |  |
| S7 | 2026-01-29 12:44 | followup_due：1月29日 12:44 复查：①查询补发（REQ-00309）包裹是否已 | parcel.picked_up, warehouse.packed | 9 | 是 | 无 |  |

---

## CASE-0099


### 修改前

- 会话 11，客服调用 50，客户调用 4，输入 token 242491（缓存 161024），输出 23653（推理 19183），耗时 399 秒
- 观察结束：工单 `closed`；未办完 {"aftersales": [], "requests": ["REQ-00213"], "refunds": []}；客服留下的待办 []

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-23 03:04 | customer_message | customer.goal_changed, interception.requested | 16 | 是 | cancel_service_request, request_interception |  |
| S2 | 2026-01-23 08:08 | followup_due：复查未完成事项 | 无 | 9 | 否 | 无 | **是** |
| S3 | 2026-01-23 10:38 | notice：退款 RF-00068（113.90 元）已到账 | aftersale.resolved, refund.succeeded | 7 | 是 | 无 |  |
| S4 | 2026-01-23 11:55 | notice：interception REQ-00238：拦截成功，包裹正在退回仓库 | interception.completed, refund.processing, refund.requested | 12 | 是 | request_refund |  |
| S5 | 2026-01-24 11:55 | followup_due：复查可躺款退款 RF-00084（635.80 元）到账情况；到账后确认 | 无 | 7 | 否 | 无 | **是** |
| S6 | 2026-01-24 19:55 | followup_due：复查可躺款退款 RF-00084（635.80 元）到账情况；到账后确认 | 无 | 6 | 否 | 无 | **是** |
| S7 | 2026-01-25 03:55 | followup_due：复查可躺款退款 RF-00084（635.80 元）到账情况；到账后确认 | 无 | 5 | 否 | 无 | **是** |
| S8 | 2026-01-25 11:55 | followup_due：复查可躺款退款 RF-00084（635.80 元）到账情况；到账后确认 | 无 | 6 | 否 | 无 | **是** |
| S9 | 2026-01-25 19:55 | followup_due：复查可躺款退款 RF-00084（635.80 元）到账情况；到账后确认 | parcel.returned, warehouse.return_inspected | 7 | 否 | 无 |  |
| S10 | 2026-01-26 03:55 | followup_due：复查可躺款退款 RF-00084（635.80 元）到账情况；到账后确认 | 无 | 6 | 否 | 无 | **是** |
| S11 | 2026-01-26 11:55 | followup_due：退款 RF-00084（635.80 元）已到账 | aftersale.resolved, refund.succeeded | 7 | 是 | 无 |  |

### 修改后

- 会话 5，客服调用 29，客户调用 4，输入 token 144210（缓存 109376），输出 18805（推理 16391），耗时 351 秒
- 观察结束：工单 `closed`；未办完 {"aftersales": [], "requests": ["REQ-00213"], "refunds": []}；客服留下的待办 []

| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |
|---|---|---|---|---|---|---|---|
| S1 | 2026-01-23 03:04 | customer_message | customer.goal_changed, interception.requested | 15 | 是 | request_interception |  |
| S2 | 2026-01-23 08:08 | followup_due：复查未完成事项 | 无 | 10 | 否 | 无 | **是** |
| S3 | 2026-01-23 10:38 | notice：退款 RF-00068（113.90 元）已到账 | aftersale.resolved, refund.succeeded | 5 | 是 | 无 |  |
| S4 | 2026-01-23 11:55 | notice：interception REQ-00238：拦截成功，包裹正在退回仓库 | interception.completed, refund.processing, refund.requested | 9 | 是 | request_refund |  |
| S5 | 2026-01-26 12:10 | notice：退款 RF-00084（635.80 元）已到账 | aftersale.resolved, parcel.returned, refund.succeeded, warehouse.return_inspected | 6 | 是 | 无 |  |

## 读这份对比时要注意

- 修改前：重复确认 19 次，其中 4 次是接手前同事留下的“复查未完成事项”跟进（不是被测模型安排的），其余 15 次是模型自己安排的跟进。
- 修改后：重复确认 5 次，其中 3 次是接手前同事留下的“复查未完成事项”跟进（不是被测模型安排的），其余 2 次是模型自己安排的跟进。
- 两次运行不是逐字节可比的：修改后的提示词不同，模型的措辞和决定随之不同，之后的客户回复、业务路径也会分叉。例如 CASE-0107 两次都是确认丢件后客户选了补发，但修改后客服提出了一笔 12.10 元延误补偿，客户同意，于是多出一笔退款 RF-00118，后续业务事实并不完全相同。只有起始快照、模型和观察时长是相同的。
- 每个模型只跑了一次，单题的差异不能当作稳定结论；会话数从 37 降到 23 的方向在 5 题中有 4 题一致，CASE-0002 没有变化（它的唯一一次跟进本来就不是重复）。
- 耗时没有同步下降：模型调用累计耗时 1192→1174 秒，因为 CASE-0002、0100、0107 变慢了（CASE-0100 的推理 token 从 4107 增到 7948）。单次会话内的查询次数没有明显变化，省下来的主要是会话数。
- 观察结束时仍有未办完的事项：CASE-0124 退款 RF-00109 在途且客服没有留下待办，依赖退款通知唤醒；CASE-0107 工单没有关闭，补发请求 REQ-00309 和退款 RF-00118 都还在进行。这些没有被当作失败或成功。


---

说明：表中“之间世界新事实”是上一次会话到本次会话之间世界里记录的、与订单有关的事实种类（模型自己的操作、工单记录和库存预留除外），即使世界里发生了，也只有通知或模型自己查询才会让客服知道。完整轨迹见两个目录里的 trajectory.jsonl 和 llm_agent.jsonl。

