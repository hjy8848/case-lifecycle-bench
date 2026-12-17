### 每题总量

| 案例 | 会话 | 客服调用 | 客户调用 | 客服输入 | 客服输出 | 其中推理 | 客户输入 | 客户输出 | 其中推理 | 模型耗时秒 | 重试 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| CASE-0001 | 1 | 6 | 1 | 21375 | 760 | 418 | 687 | 218 | 186 | 22 | 0 |
| CASE-0012 | 6 | 34 | 8 | 163878 | 20564 | 16144 | 12081 | 4484 | 3906 | 358 | 0 |


### 客服输入 Token 的构成

| 案例 | 输入合计 | 工具定义 | 系统提示 | 其余（唤醒信息、对话、工具结果） | 会话内重复发送 |
|---|---|---|---|---|---|
| CASE-0001 | 21375 | 16080（75%） | 858 | 4437 | 17417（81%） |
| CASE-0012 | 163878 | 91120（56%） | 4862 | 67896 | 129003（79%） |


“会话内重复发送”指同一会话里前一次调用已经发过的内容在下一次调用里再发一遍，它包含工具定义那一列，两列不能相加。


### 重复查询

| 案例 | 只读查询次数 | 同一会话内重复且结果未变 | 后续会话重查且结果未变 | 重查但结果已变 |
|---|---|---|---|---|
| CASE-0001 | 4 | 0 | 0 | 0 |
| CASE-0012 | 29 | 0 | 5 | 13 |


### 会话做了什么

| 案例 | 有业务操作（次 / 输入） | 只回复或通知（次 / 输入） | 只记录或排跟进（次 / 输入） | 什么都没做（次 / 输入） |
|---|---|---|---|---|
| CASE-0001 | 1 / 21375 | 0 / 0 | 0 / 0 | 0 / 0 |
| CASE-0012 | 4 / 136508 | 2 / 27370 | 0 / 0 | 0 / 0 |


### 逐会话的上下文长度


#### CASE-0001

| 会话 | 虚拟时间 | 唤醒原因 | 结果 | 模型调用 | 工具调用 | 首次输入 | 末次输入 | 输入合计 | 输出 | 秒 |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | 2026-01-06 10:08 | customer_message | 有业务操作 | 6 | 9 | 2929 | 3958 | 21375 | 760 | 17.4 |


#### CASE-0012

| 会话 | 虚拟时间 | 唤醒原因 | 结果 | 模型调用 | 工具调用 | 首次输入 | 末次输入 | 输入合计 | 输出 | 秒 |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | 2026-01-09 16:34 | customer_message | 有业务操作 | 9 | 12 | 2921 | 4554 | 35659 | 873 | 20.5 |
| S2 | 2026-01-09 17:19 | notice | 有业务操作 | 5 | 13 | 2920 | 5682 | 22461 | 2713 | 32.0 |
| S3 | 2026-01-09 18:19 | notice | 有业务操作 | 8 | 14 | 2909 | 6488 | 43210 | 4258 | 55.8 |
| S4 | 2026-01-09 22:19 | followup_due | 只回复或通知 | 3 | 6 | 2957 | 5417 | 13247 | 9164 | 93.4 |
| S5 | 2026-01-10 22:19 | followup_due | 只回复或通知 | 3 | 6 | 2987 | 5854 | 14123 | 2462 | 26.6 |
| S6 | 2026-01-11 18:34 | notice | 有业务操作 | 6 | 9 | 2925 | 6880 | 35178 | 1094 | 17.9 |


### 工具使用

| 工具 | 次数 | 返回字符合计 |
|---|---|---|
| send_message | 8 | 48 |
| get_ticket | 7 | 17372 |
| add_ticket_note | 7 |  |
| end_session | 6 |  |
| get_aftersale | 5 | 2277 |
| schedule_followup | 5 |  |
| get_order | 4 | 1881 |
| get_customer | 3 | 139 |
| close_ticket | 3 |  |
| get_merchant_policy | 3 | 1197 |
| cancel_followup | 3 |  |
| list_refunds | 3 | 823 |
| get_payment | 2 |  |
| get_request_status | 2 |  |
| track_parcel | 2 | 763 |
| request_address_change | 1 | 233 |
| request_cancel | 1 |  |
| request_interception | 1 |  |
| get_refund_eligibility | 1 |  |
| list_fulfillments | 1 |  |
| request_refund | 1 |  |


40 个工具里这批案例没用到 19 个：get_current_time, search_tickets, create_ticket, handoff_ticket, get_availability, get_inbound_stock, reserve_replacement, release_reservation, get_delivery_evidence, request_carrier_investigation, request_warehouse_check, retry_refund, get_dispute, create_return, create_replacement, request_reshipment, create_repair, cancel_service_request, list_followups。
