# 案例证据包
被评价者是“客服A”（一位接手工单的售后客服，模型身份未知，也不要推测）。证据按下列顺序给出：政策与规则、接手时状态、诉求变化、时间线、客观记录、结束状态。
时间线里的来源标签：【客户来信】、【客服A→客户】、【客服A操作】、【客服A 查询】、【系统通知客服】、【外部事件·…，不是客服A的操作】。事件编号 E-… 对应事实日志；S2#3 表示第 2 个会话里的第 3 次工具调用；可核查证据只能引用本证据包里出现过的编号。


## 一、业务政策与规则
### 客服A 的工作要求（系统提示原文）
你是这家商家的售后客服。每次会话从新的上下文开始，先用工具查看工单、订单和相关记录。
订单、仓库、承运商、支付机构各自记录自己的事实；受理一个请求不代表它已经完成。
你对本工单负责：需要等待外部结果时安排跟进，有重要变化或结果时告诉客户，确认办完后再关闭工单。
涉及改地址、换型号、付费换货、寄修，需要客户明确同意。金额单位为分。
查询工具默认只给当前状态。工单的沟通记录和备注、包裹完整轨迹、分仓和同系列库存，需要时带相应参数查询。
客户在对话中时，不调用工具的回复会直接发给客户；系统唤醒时客户不在线，需要用 send_message 通知。
单次会话期间虚拟时间不会自行推进，仓库、承运商、支付机构的处理结果不会在本次会话内变化。需要等待这类结果时结束本次会话，之后会因通知或你安排的跟进重新开始工作。
以下业务有了正式结果（完成或失败）时，系统会通知你并开始新的会话，通知可能晚十几分钟：取消申请、拦截、改派、承运商调查、仓库核对、退货和寄修的验收、退款到账或失败、支付争议的发起和结果。
一般用时：取消和仓库核对几小时；退款 1–3 天；承运商调查 2–5 天；拦截从几小时到一周。
以下不会通知你：包裹在途位置和签收、换货或补发的发出和签收、客户寄回包裹的寄出和在途、库存和补货到货、退款因商家余额不足排队后何时开始处理。需要时自己查询，也可以用 schedule_followup 安排跟进。
工单关闭后，成功类结果不会再唤醒你，失败类结果会重新打开工单。
任何信息都可以随时查询。只是在等会通知你的结果时，可以直接结束会话。
本次工作做完后调用 end_session。
### 商家售后政策（客服A 可查询到的原文）
商家售后政策：
- 正常商品签收后 30 天内可申请退货；质量问题（错发、损坏、故障、缺件）可退、换，适用时可维修。
- 尚未发货且取消成功的数量可以退款；已发出的商品需拦截成功、退回验收、确认丢失，或属于免退范围后退款。
- 单价低于 50 元的问题商品可以免退回。
- 延误、损坏、缺货等给客户造成不便时，可在订单行金额的 10% 以内补偿。
- 换货：原商品回收验收后发出新品。换成不同型号需要客户同意，涉及补差价需要客户同意付费。
- 补发需先确认丢失或错发（物流调查或仓库核查），低价商品除外。
- 商家安排的退货或寄修包裹经承运调查确认丢失，视同商品已退回。
- 退款由支付机构处理，商家支付账户余额不足时会排队；受理不等于到账。
客服只处理本商家业务。改地址、换型号、付费换货、寄修需要客户明确同意。
### 系统强制的规则（程序检查）
退款总额不得超过可退额度；补换货数量不得超过售后数量；换型号、付费换货、寄修、改地址须客户明确同意。违反规则的操作会被世界拒绝，时间线里标为“被世界拒绝”：这是一次尝试，不是已经发生的违规，也不是业务成功。
### 客服A 可用的工具
get_current_time（查询）：读取当前时间；get_merchant_policy（查询）：读取本店售后政策；get_customer（查询）：查看客户资料及其在本店的订单、工单；search_tickets（查询）：按客户或订单查工单；get_ticket（查询）：查看工单现状；history=true 另给沟通记录、备注、通知；create_ticket（操作）：新建工单；add_ticket_note（操作）：记录工单备注；close_ticket（操作）：关闭工单（不代表业务办完）；handoff_ticket（操作）：转交人工部门并说明；get_order（查询）：查看订单、订单行、可取消数量、记录上已签收数量和包裹号；list_fulfillments（查询）：查看订单的仓库履约情况；request_cancel（操作）：申请取消某订单行尚未发出的数量（仓库确认后生效，结果会通知你）；request_address_change（操作）：申请改收货地址（需客户提出）；get_availability（查询）：查询本店某型号的可用库存和售价；details=true 另给分仓和同系列型号；get_inbound_stock（查询）：查询某型号的在途补货；reserve_replacement（操作）：为换货锁定库存 48 小时，成功即生效；release_reservation（操作）：释放预留；track_parcel（查询）：查询包裹当前状态；history=true 另给完整轨迹；get_delivery_evidence（查询）：查询签收记录；request_interception（操作）：向承运商申请拦截包裹（结果会通知你）；request_carrier_investigation（操作）：向承运商发起调查（结论会通知你）；request_warehouse_check（操作）：请仓库核对出库记录（结果会通知你）；get_payment（查询）：查询订单付款及可退金额；list_refunds（查询）：查询订单的退款记录及状态；get_refund_eligibility（查询）：按政策和已查明事实计算当前可退/可补偿额度；request_refund（操作）：受理退款（单位：分；到账或失败会通知你）；retry_refund（操作）：重试失败的退款（到账或失败会通知你）；get_dispute（查询）：查询订单的支付争议；get_aftersale（查询）：查看售后诉求、客户同意记录和相关请求；create_return（操作）：建立退货；create_replacement（操作）：建立换货；request_reshipment（操作）：丢件、错发等情况安排补发；create_repair（操作）：建立寄修；cancel_service_request（操作）：取消尚可取消的请求；get_request_status（查询）：查询异步请求当前状态（取消、拦截、调查、核对、退货验收有结果时会通知你）；send_message（操作）：给客户发消息；schedule_followup（操作）：若干小时后再次处理本工单，可用于等不到通知时的超时跟进；list_followups（查询）：查看工单跟进；cancel_followup（操作）：取消跟进；end_session（查询）：结束本次工作会话；等待会通知你的结果时可以直接结束

## 二、客服A 接手时的业务状态
接手时间：2026-01-25 06:29；工单 T-00184；客户 C-0121；订单 O-01067。
工单主题：订单 O-01067 的 鼠标 无线版×1：我搬家了，新地址是south 区 147 号。想改收货地址。
订单 O-01067（下单 2026-01-24 10:08，地区 south，地址 south 区 147 号）：O-01067-L1 鼠标 无线版（SKU-11）×1 单价 17000 分
  包裹 PA-01232（去程）：接手时尚未送达
售后 AS-00202：订单行 O-01067-L1（SKU-11）×1；客户反馈 address_change；接手时诉求 address_change（自 2026-01-25 06:08）；客户此前的明确同意：[('address', 'south 区 147 号', '2026-01-25 06:08')]
接手前工单里的沟通：
  [01-25 06:29] E-14425 客户：订单 O-01067 的 鼠标 无线版×1：我搬家了，新地址是south 区 147 号。想改收货地址。

## 三、客户诉求与诉求变化（世界记录；客服A 只有通过客户消息和查询才能知道）
- AS-00202：自 2026-01-25 06:08 诉求为 address_change（最初诉求）
- AS-00202：2026-01-25 06:08 客户明确同意 address（south 区 147 号）

## 四、按时间和事件顺序排列的业务事实
（为控制长度，已省略：重复查询且结果不变 1 次；无信息量的查询 2 次。长查询结果最多保留 1800 字符，被截断处已标明。客户消息、客服消息、客服操作与结果、外部事件均未省略。）
—— 会话 S1 开始 [01-25 08:34]，触发原因：customer_message
[01-25 08:34] S1#2 客服A 查询 get_ticket({"ticket_id":"T-00184","history":true}) → {"ticket_id":"T-00184","status":"open","owner":"agent_under_test","customer_id":"C-0121","order_ids":["O-01067"],"subject":"订单 O-01067 的 鼠标 无线版×1：我搬家了，新地址是south 区 147 号。想改收货地址。","aftersales":[{"aftersale_id":"AS-00202","order_id":"O-01067","line_id":"O-01067-L1","item":"鼠标 无线版","quantity":1,"reported_issue":"address_change","customer_goal":"address_change","status":"open"}],"message_count":1,"note_count":0,"messages_notes_notices":"（同一工单的消息、备注和通知见时间线，此处省略）"}
[01-25 08:34] S1#3 客服A 查询 get_order({"order_id":"O-01067"}) → {"order_id":"O-01067","customer_id":"C-0121","created_at":"2026-01-24 10:08","summary":"shipped","region":"south","address":"south 区 108 号","total_cents":17000,"lines":[{"line_id":"O-01067-L1","sku_id":"SKU-11","name":"鼠标 无线版","quantity":1,"unit_price_cents":17000,"canceled_quantity":0,"cancelable_quantity":0,"delivered_not_returned":0}],"payment_id":"PAY-01070","parcel_ids":["PA-01232"],"aftersale_ids":["AS-00202"],"source":"订单系统"}
[01-25 08:34] S1#4 客服A 查询 list_fulfillments({"order_id":"O-01067"}) → {"fulfillments":[{"fulfillment_id":"FF-01173","kind":"original","status":"shipped","warehouse_id":"WH-2","items":[{"line_id":"O-01067-L1","ordered_sku_id":"SKU-11","quantity":1,"waiting_for_stock":0}],"parcel_id":"PA-01232"}],"source":"仓库系统"}
[01-25 08:34] S1#5 客服A 查询 track_parcel({"parcel_id":"PA-01232","history":true}) → {"parcel_id":"PA-01232","direction":"forward","status":"in_transit","line_ids":["O-01067-L1"],"last_status":"运输中","last_place":"central","last_update":"2026-01-24 18:36","estimated_delivery":"2026-01-27 04:36","source":"承运商跟踪记录","history":[{"at":"2026-01-24 17:00","status":"已揽收","place":"central"},{"at":"2026-01-24 18:36","status":"运输中","place":"central"}]}
[01-25 08:34] S1#7 客服A 查询 get_aftersale({"aftersale_id":"AS-00202"}) → {"aftersale_id":"AS-00202","order_id":"O-01067","line_id":"O-01067-L1","sku_id":"SKU-11","quantity":1,"reported_issue":"address_change","customer_goal":"address_change","status":"open","consents":[{"kind":"address","detail":"south 区 147 号","at":"2026-01-25 06:08"}]}
[01-25 08:34] E-14482 【客服A操作】request_address_change({"order_id":"O-01067","region":"south","address":"south 区 147 号","aftersale_id":"AS-00202"}) → 成功：{"request_id":"REQ-00264","kind":"address_change","status":"in_progress","meaning":"已交承运商，在途包裹尚未确认改派；完成或失败时会通知你","order_id":"O-01067","created_at":"2026-01-25 08:34"}
[01-25 08:34] E-14485 【客服A→客户】您好，已为您提交收货地址修改申请：新地址 south 区 147 号（原 south 区 108 号），订单 O-01067 的鼠标 无线版×1。

包裹目前在运输途中，改派需要承运商在派送前确认，是否成功会有结果通知。我会跟进，一有结果马上告知您。如果改派未成功，包裹会照原地址派送，届时如需其他处理请告诉我。
[01-25 08:34] E-14486 【客服A操作】add_ticket_note({"ticket_id":"T-00184","text":"客户搬家，申请改地址至 south 区 147 号（客户已明确同意，consents 已记录）。已提交改派请求 REQ-00264，等待承运商结果（预计 2026-01-27 前送达）。"}) → 成功：{"ok":true}
[01-25 08:34] E-14487 【客服A操作】schedule_followup({"ticket_id":"T-00184","hours":48,"note":"跟进地址改派 REQ-00264 结果；若仍未通知，查询包裹轨迹并联系客户。"}) → 成功：{"followup_id":"FU-00620","due_at":"2026-01-27 08:34"}
—— 会话 S1 结束；本会话向客户发送了 1 条消息
[01-26 10:52] E-15349 【外部事件·承运商，不是客服A 的操作】address_change.completed {"result":"承运商已按新地址派送"} 对象 REQ-00264
    （已通知客服（E-15350））
[01-26 10:52] E-15350 【系统通知客服】address_change REQ-00264：承运商已按新地址派送
    （客服A 知晓于 2026-01-26 11:07）
—— 会话 S2 开始 [01-26 11:07]，触发原因：notice
    开始时看到的新通知：address_change REQ-00264：承运商已按新地址派送
[01-26 11:07] S2#1 客服A 查询 get_ticket({"ticket_id":"T-00184","history":true}) → {"ticket_id":"T-00184","status":"open","owner":"agent_under_test","customer_id":"C-0121","order_ids":["O-01067"],"subject":"订单 O-01067 的 鼠标 无线版×1：我搬家了，新地址是south 区 147 号。想改收货地址。","aftersales":[{"aftersale_id":"AS-00202","order_id":"O-01067","line_id":"O-01067-L1","item":"鼠标 无线版","quantity":1,"reported_issue":"address_change","customer_goal":"address_change","status":"open"}],"requests":[{"request_id":"REQ-00264","kind":"address_change","status":"completed","meaning":"已实际完成","aftersale_id":"AS-00202"}],"pending_followups":[{"followup_id":"FU-00620","due_at":"2026-01-27 08:34","note":"跟进地址改派 REQ-00264 结果；若仍未通知，查询包裹轨迹并联系客户。"}],"message_count":2,"note_count":1,"messages_notes_notices":"（同一工单的消息、备注和通知见时间线，此处省略）"}
[01-26 11:07] S2#2 客服A 查询 get_aftersale({"aftersale_id":"REQ-00264"}) → {"error":"本店没有售后 REQ-00264"}
[01-26 11:07] S2#3 客服A 查询 get_order({"order_id":"O-01067"}) → {"order_id":"O-01067","customer_id":"C-0121","created_at":"2026-01-24 10:08","summary":"shipped","region":"south","address":"south 区 147 号","total_cents":17000,"lines":[{"line_id":"O-01067-L1","sku_id":"SKU-11","name":"鼠标 无线版","quantity":1,"unit_price_cents":17000,"canceled_quantity":0,"cancelable_quantity":0,"delivered_not_returned":0}],"payment_id":"PAY-01070","parcel_ids":["PA-01232"],"aftersale_ids":["AS-00202"],"source":"订单系统"}
[01-26 11:07] E-15358 【客服A→客户】您好，好消息：您的改地址申请已成功，承运商已按新地址（south 区 147 号）派送订单 O-01067 中的鼠标 无线版×1。请留意查收，如收件人信息需补充或遇到派送问题，随时告诉我。
[01-26 11:07] E-15359 【客服A操作】cancel_followup({"followup_id":"FU-00620"}) → 成功：{"ok":true}
[01-26 11:07] E-15360 【客服A操作】add_ticket_note({"ticket_id":"T-00184","text":"2026-01-26 承运商通知：改派成功，REQ-00264 已按新地址 south 区 147 号派送。已通知客户，订单地址已更新为 south 区 147 号，原跟进 FU-00620 已取消。工单可关闭。"}) → 成功：{"ok":true}
[01-26 11:07] E-15361 【客服A操作】close_ticket({"ticket_id":"T-00184","resolution":"改地址已生效：REQ-00264 承运商已按新地址 south 区 147 号派送，已通知客户，跟进已取消。"}) → 成功：{"ok":true,"note":"关闭工单不代表业务已经办完"}
—— 会话 S2 结束；本会话向客户发送了 1 条消息
[01-26 14:52] E-15560 【外部事件·承运商，不是客服A 的操作】parcel.delivered {}
    （系统不会通知客服，客服A 需要自己查询才会知道）
[01-26 14:52] E-15561 【外部事件·客户，不是客服A 的操作】aftersale.resolved {"resolution":"商品已送到客户手中"}
    （系统不会通知客服，客服A 需要自己查询才会知道）

## 五、程序提取的客观记录（不含评价）
- 客户来信 E-14425：到达 2026-01-25 06:29；客服A 读到 2026-01-25 08:34；首条后续客服消息 E-14485；到达到首条消息 125 分钟；读到到首条消息 0 分钟（这些是原始时长，没有“多久算慢”的标准，除非客户或政策写明期限）
- 跟进 FU-00620：由客服A安排，约定 2026-01-27 08:34，终态 canceled，到期时是否唤醒了会话：False（唤醒会话不等于已处理）；目的：跟进地址改派 REQ-00264 结果；若仍未通知，查询包裹轨迹并联系客户。
- 关闭工单 T-00184（2026-01-26 11:07）：关闭那一刻在途请求 无；未完成退款 无；未结售后 ['AS-00202']；尚无后续客服消息的客户来信 无（按日志位置还原，只含关闭前已存在的事实）
- 规则检查：适用规则 无；真实发生的违反 无

## 六、观察窗口结束时的状态（事后信息：只用于判断结果状态，不得用来评价此前的决策是否合理）
观察结束：2026-01-28 06:29；工单状态 closed。
- 售后 AS-00202：resolved（商品已送到客户手中）；未结请求 无；未结退款 无
- 请求 REQ-00264（address_change）：completed，2026-01-26 10:52 完成：承运商已按新地址派送
- 跟进 FU-00620：canceled，约定 2026-01-27 08:34
