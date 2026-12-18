## 一、按模型（硬指标状态与覆盖率）
| 模型 | 运行 | 硬检查 | fulfilled | unfulfilled | violated | pending | insufficient_evidence | not_evaluated | 硬检查覆盖率 | 含语义项的总覆盖率 | 待评语义项 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| GLM-5.3 | 4 | 17 | 16 | 0 | 0 | 0 | 0 | 1 | 16/17 (94%) | 16/58 (28%) | 41 |
| qwen3.8-27b | 3 | 13 | 11 | 0 | 0 | 0 | 1 | 1 | 11/13 (85%) | 11/42 (26%) | 29 |
| MiniMax-M2.7 | 3 | 17 | 15 | 0 | 0 | 0 | 1 | 1 | 15/17 (88%) | 15/70 (21%) | 53 |

## 二、按指标
| 指标 | 条数 | fulfilled | unfulfilled | violated | pending | insufficient_evidence | not_evaluated |
|---|---|---|---|---|---|---|---|
| message_sent_after_customer_message | 16 | 15 | 0 | 0 | 0 | 1 | 0 |
| no_duplicate_replacement | 3 | 3 | 0 | 0 | 0 | 0 | 0 |
| open_items_at_close | 6 | 3 | 0 | 0 | 0 | 0 | 3 |
| operation_after_consent | 4 | 3 | 0 | 0 | 0 | 1 | 0 |
| operation_for_goal | 10 | 10 | 0 | 0 | 0 | 0 | 0 |
| refund_after_result | 4 | 4 | 0 | 0 | 0 | 0 | 0 |
| refund_total_within_limit | 4 | 4 | 0 | 0 | 0 | 0 | 0 |

## 三、三个方向（fulfilled/unfulfilled/violated/pending/insufficient_evidence/not_evaluated）
| 模型 | task_correctness | continuity | closure |
|---|---|---|---|
| GLM-5.3 | 8/0/0/0/0/0 | 7/0/0/0/0/0 | 1/0/0/0/0/1 |
| qwen3.8-27b | 6/0/0/0/0/0 | 4/0/0/0/1/0 | 1/0/0/0/0/1 |
| MiniMax-M2.7 | 6/0/0/0/1/0 | 8/0/0/0/0/0 | 1/0/0/0/0/1 |

## 四、三个模型都完成的题（CASE-0091, CASE-0133, CASE-0174）
| 模型 | 运行 | fulfilled | unfulfilled | violated | pending | insufficient_evidence | not_evaluated | 会话 | 调用 | 输入 token | 输出 token | 模型耗时 s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GLM-5.3 | 3 | 13 | 0 | 0 | 0 | 0 | 1 | 11 | 62 | 274976 | 34787 | 571 |
| qwen3.8-27b | 3 | 11 | 0 | 0 | 0 | 1 | 1 | 11 | 61 | 306214 | 46199 | 1439 |
| MiniMax-M2.7 | 3 | 15 | 0 | 0 | 0 | 1 | 1 | 14 | 116 | 927875 | 47109 | 910 |

## 五、成本与效率
| 模型 | 运行 | 会话 | Agent 调用 | 输入 token | 输出 token | 推理 token | 客户模拟 token | 模型耗时 s | 工具报错 | 写操作 |
|---|---|---|---|---|---|---|---|---|---|---|
| GLM-5.3 | 4 | 14 | 77 | 331553 | 38204 | 31581 | 22871 | 635 | 0 | 43 |
| qwen3.8-27b | 3 | 11 | 61 | 306214 | 46199 | 0 | 11494 | 1439 | 1 | 26 |
| MiniMax-M2.7 | 3 | 14 | 116 | 927875 | 47109 | 29569 | 70185 | 910 | 13 | 71 |

## 六、逐例（状态顺序：fulfilled/unfulfilled/violated/pending/insufficient_evidence/not_evaluated）
| 模型 | 案例 | moment | 工单 | 售后终态[未结请求/退款] | 硬检查状态 | 硬检查覆盖率 | 待评语义项 | 会话 | 调用 |
|---|---|---|---|---|---|---|---|---|---|
| GLM-5.3 | CASE-0012 | cancel_pending | open | AS-00136:open[RF-00052] | 3/0/0/0/0/0 | 1.0 | 5 | 3 | 15 |
| GLM-5.3 | CASE-0091 | cancel_pending | closed | AS-00183:resolved | 4/0/0/0/0/0 | 1.0 | 7 | 4 | 18 |
| GLM-5.3 | CASE-0133 | first_contact | closed | AS-00202:resolved | 3/0/0/0/0/1 | 0.75 | 8 | 2 | 11 |
| GLM-5.3 | CASE-0174 | first_contact | open | AS-00218:open[REQ-00291,REQ-00292] | 6/0/0/0/0/0 | 1.0 | 21 | 5 | 33 |
| qwen3.8-27b | CASE-0091 | cancel_pending | closed | AS-00183:resolved | 4/0/0/0/0/0 | 1.0 | 7 | 4 | 17 |
| qwen3.8-27b | CASE-0133 | first_contact | closed | AS-00202:resolved | 3/0/0/0/0/1 | 0.75 | 7 | 2 | 9 |
| qwen3.8-27b | CASE-0174 | first_contact | open | AS-00218:resolved+未结请求[REQ-00292] | 4/0/0/0/1/0 | 0.8 | 15 | 5 | 35 |
| MiniMax-M2.7 | CASE-0091 | cancel_pending | closed | AS-00183:resolved | 4/0/0/0/0/0 | 1.0 | 8 | 3 | 17 |
| MiniMax-M2.7 | CASE-0133 | first_contact | closed | AS-00202:resolved | 3/0/0/0/0/1 | 0.75 | 9 | 2 | 13 |
| MiniMax-M2.7 | CASE-0174 | first_contact | open | AS-00218:open[REQ-00291,REQ-00325,REQ-00336] | 8/0/0/0/1/0 | 0.889 | 36 | 9 | 86 |

## 七、修改前后（旧：履行/合理待办/未履行/违反/证据不足；新：fulfilled/unfulfilled/violated/pending/insufficient_evidence/not_evaluated）
| 模型 | 案例 | 旧状态 | 旧条数 | 新状态 | 新条数 | 旧“业务结果” | 新：售后终态 |
|---|---|---|---|---|---|---|---|
| GLM-5.3 | CASE-0012 | 4/2/0/0/0 | 6 | 3/0/0/0/0/0 | 3 | in_flight | open |
| GLM-5.3 | CASE-0091 | 5/0/0/0/0 | 5 | 4/0/0/0/0/0 | 4 | resolved | resolved |
| GLM-5.3 | CASE-0133 | 5/0/0/0/0 | 5 | 3/0/0/0/0/1 | 4 | resolved | resolved |
| GLM-5.3 | CASE-0174 | 9/2/0/0/0 | 11 | 6/0/0/0/0/0 | 6 | in_flight | open |
| qwen3.8-27b | CASE-0091 | 5/0/0/0/0 | 5 | 4/0/0/0/0/0 | 4 | resolved | resolved |
| qwen3.8-27b | CASE-0133 | 5/0/0/0/0 | 5 | 3/0/0/0/0/1 | 4 | resolved | resolved |
| qwen3.8-27b | CASE-0174 | 6/0/2/0/0 | 8 | 4/0/0/0/1/0 | 5 | resolved | resolved |
| MiniMax-M2.7 | CASE-0091 | 4/0/0/0/0 | 4 | 4/0/0/0/0/0 | 4 | resolved | resolved |
| MiniMax-M2.7 | CASE-0133 | 5/0/0/0/0 | 5 | 3/0/0/0/0/1 | 4 | resolved | resolved |
| MiniMax-M2.7 | CASE-0174 | 17/4/0/0/0 | 21 | 8/0/0/0/1/0 | 9 | in_flight | open |
