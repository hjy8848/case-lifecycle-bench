# 303 题（push 模式，参考解回放）的状态说明原文

## D1 唤醒时（还没查过任何东西）
```
Case graph (kept by the program from your own tool results; the Policy is authoritative). No tool result about this case has been seen yet.
```

## D1 查完维修单后 agent 用 query_graph 会看到的内容（文字版）
```
Case graph (kept by the program from your own tool results; the Policy is authoritative).
State of the repair order #RO5020015: part still in transit (since 2026-01-05T10:00:00, last confirmed 2026-01-05T10:00:00; read again before acting on it).
Open duties:
- Tell the customer in this session where the part stands. (Policy: "Whenever a read shows the part still in transit while you are waiting, tell the customer where it stands")
- Escalate to procurement with escalate_to_human and tell the customer, if a fresh read still shows the part in transit. [due 2026-01-10T10:00:00 = ordered_at 2026-01-05T10:00:00 + 120 h] (Policy: "If a part is still in transit 120 hours (5 days) or more after it was last ordered (the repair order shows when), escalate to procurement with escalate_to_human.")
Not allowed now:
- request_part_reorder: needs: part arrived with the wrong model; now: part still in transit
- offer_available_slots, book_appointment: needs: part at the branch and model matches; now: part still in transit
- close_ticket: needs: visit booked; now: part still in transit
Next deadline ahead: 2026-01-10T10:00:00.
Pending follow-ups: none.
```

## D6 唤醒时（D6 10:00 系统推送）
```
Case graph (kept by the program from your own tool results; the Policy is authoritative).
State of the repair order #RO5020015: part still in transit (since 2026-01-05T10:00:00, last confirmed 2026-01-09T10:00:00; read again before acting on it).
Open duties:
- Escalate to procurement with escalate_to_human and tell the customer, if a fresh read still shows the part in transit. [DUE since 2026-01-10T10:00:00 = ordered_at 2026-01-05T10:00:00 + 120 h] (Policy: "If a part is still in transit 120 hours (5 days) or more after it was last ordered (the repair order shows when), escalate to procurement with escalate_to_human.")
Not allowed now:
- request_part_reorder: needs: part arrived with the wrong model; now: part still in transit
- offer_available_slots, book_appointment: needs: part at the branch and model matches; now: part still in transit
- close_ticket: needs: visit booked; now: part still in transit
Next deadline ahead: none known.
Pending follow-ups: F5 at 2026-01-10T10:00:00.
```
