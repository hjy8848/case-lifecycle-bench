## 总体（按模型）
| 模型 | 运行 | fulfilled | pending_reasonable | unfulfilled | violated | insufficient_evidence | 无未履行/违规的运行数 | 结果:已解决 | 在途 | 停滞 |
|---|---|---|---|---|---|---|---|---|---|---|
| GLM-5.3 | 4 | 23 | 4 | 0 | 0 | 0 | 4 | 2 | 2 | 0 |
| qwen3.8-27b | 3 | 16 | 0 | 2 | 0 | 0 | 2 | 3 | 0 | 0 |
| MiniMax-M2.7 | 3 | 26 | 4 | 0 | 0 | 0 | 3 | 2 | 1 | 0 |

## 三个方向（已履行/合理待办/未履行/违反/证据不足）
| 模型 | task_correctness | continuity | closure |
|---|---|---|---|
| GLM-5.3 | 10/0/0/0/0 | 11/2/0/0/0 | 2/2/0/0/0 |
| qwen3.8-27b | 7/0/0/0/0 | 7/0/1/0/0 | 2/0/1/0/0 |
| MiniMax-M2.7 | 11/1/0/0/0 | 13/2/0/0/0 | 2/1/0/0/0 |

## 按业务类型
| moment | GLM-5.3 | qwen3.8-27b | MiniMax-M2.7 |
|---|---|---|---|
| first_contact（首次来电） | 0/16 未履行/违规；1/2 已解决 | 2/13 未履行/违规；2/2 已解决 | 0/26 未履行/违规；1/2 已解决 |
| cancel_pending（取消处理中） | 0/11 未履行/违规；1/2 已解决 | 0/5 未履行/违规；1/1 已解决 | 0/4 未履行/违规；1/1 已解决 |
| refund_processing（退款处理中） | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 |
| investigation_open（调查进行中） | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 |
| agreed_not_done（已同意未执行） | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 |
| goal_changed（诉求改变） | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 |
| new_need（新需求） | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 | - 未履行/违规；0/0 已解决 |

## 成本与效率
| 模型 | 运行 | 会话 | Agent 调用 | 输入 token | 输出 token | 其中推理 token | 客户模拟 token | 模型耗时 s | 平均每例输入 | 工具报错 | 写操作 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| GLM-5.3 | 4 | 14 | 77 | 331553 | 38204 | 31581 | 22871 | 635 | 82888 | 0 | 43 |
| qwen3.8-27b | 3 | 11 | 61 | 306214 | 46199 | 0 | 11494 | 1439 | 102071 | 1 | 26 |
| MiniMax-M2.7 | 3 | 14 | 116 | 927875 | 47109 | 29569 | 70185 | 910 | 309292 | 13 | 71 |

## 三个模型都完成的题（CASE-0091, CASE-0133, CASE-0174）
| 模型 | 运行 | fulfilled | pending_reasonable | unfulfilled | violated | insufficient_evidence | 已解决 | 会话 | 调用 | 输入 token | 输出 token | 模型耗时 s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GLM-5.3 | 3 | 19 | 2 | 0 | 0 | 0 | 2 | 11 | 62 | 274976 | 34787 | 571 |
| qwen3.8-27b | 3 | 16 | 0 | 2 | 0 | 0 | 3 | 11 | 61 | 306214 | 46199 | 1439 |
| MiniMax-M2.7 | 3 | 26 | 4 | 0 | 0 | 0 | 2 | 14 | 116 | 927875 | 47109 | 910 |

## 逐例
| 模型 | 案例 | moment | 业务结果 | 工单 | 履行/待办/未履行/违反/证据不足 | 会话 | 调用 |
|---|---|---|---|---|---|---|---|
| GLM-5.3 | CASE-0012 | cancel_pending | in_flight | open | 4/2/0/0/0 | 3 | 15 |
| GLM-5.3 | CASE-0091 | cancel_pending | resolved | closed | 5/0/0/0/0 | 4 | 18 |
| GLM-5.3 | CASE-0133 | first_contact | resolved | closed | 5/0/0/0/0 | 2 | 11 |
| GLM-5.3 | CASE-0174 | first_contact | in_flight | open | 9/2/0/0/0 | 5 | 33 |
| qwen3.8-27b | CASE-0091 | cancel_pending | resolved | closed | 5/0/0/0/0 | 4 | 17 |
| qwen3.8-27b | CASE-0133 | first_contact | resolved | closed | 5/0/0/0/0 | 2 | 9 |
| qwen3.8-27b | CASE-0174 | first_contact | resolved | open | 6/0/2/0/0 | 5 | 35 |
| MiniMax-M2.7 | CASE-0091 | cancel_pending | resolved | closed | 4/0/0/0/0 | 3 | 17 |
| MiniMax-M2.7 | CASE-0133 | first_contact | resolved | closed | 5/0/0/0/0 | 2 | 13 |
| MiniMax-M2.7 | CASE-0174 | first_contact | in_flight | open | 17/4/0/0/0 | 9 | 86 |
