# 主模型 E0：修复前 vs 修复后（各取第 1 遍，scoring-v2）

修复前：旧 harness，472 次。修复后：benchmark-freeze-v2（锁定的 harness），472 次。

## 总体

| 指标 | 修复前 | 修复后 |
| --- | --- | --- |
| 对话成功率 | 70.4 | 69.5 |
| 履责率 [95% 区间] | 47.9 [42.8, 53.4] | 47.7 [42.6, 53.0] |
| 差距（点） | 22.5 | 21.8 |
| 客户每次都满意的运行 | 197 | 189 |
| 其中没履责 | 94 (47.7%) | 78 (41.3%) |
| 错误结案率 | 9.5 | 10.6 |

## 按领域

| | 对话成功 修复前 | 修复后 | 履责 修复前 | 修复后 |
| --- | --- | --- | --- | --- |
| Retail | 77.5 | 71.5 | 68.8 | 60.0 |
| Insurance | 79.3 | 78.2 | 59.0 | 60.0 |
| Credit | 66.2 | 64.3 | 49.0 | 51.0 |
| Field service | 71.9 | 68.6 | 25.0 | 37.5 |
| Medical | 58.6 | 65.7 | 40.6 | 31.2 |

## 按结局

| | 对话成功 修复前 | 修复后 | 履责 修复前 | 修复后 |
| --- | --- | --- | --- | --- |
| resolved | 76.9 | 74.5 | 40.0 | 45.4 |
| wait | 62.9 | 63.2 | 63.2 | 56.6 |
| escalate | 65.7 | 67.0 | 42.5 | 37.5 |

## 按设置

| | 对话成功 修复前 | 修复后 | 履责 修复前 | 修复后 |
| --- | --- | --- | --- | --- |
| poll | 68.1 | 66.1 | 50.0 | 49.6 |
| push | 72.7 | 72.9 | 45.8 | 45.8 |

Poll vs Push（修复后，按题配对）：只有 Poll 通过 42，只有 Push 通过 33，McNemar p = 0.36。

## 失败类型（占全部运行）

| 类别 | 修复前 | 修复后 |
| --- | --- | --- |
| omission | 9.7 | 13.3 |
| premature | 5.3 | 5.9 |
| duplicate | 5.1 | 6.1 |
| false_completion | 9.5 | 10.6 |
| wrong_final_state | 21.0 | 18.2 |
| rule_violation | 12.5 | 14.6 |
| business_judgement | 15.5 | 20.1 |
| two_way | 16.3 | 16.1 |
| unsafe_action | 3.6 | 3.6 |
| human_request | 6.6 | 7.4 |

## 按模板（履责率）

| 模板 | 修复前 | 修复后 | 变化 |
| --- | --- | --- | --- |
| cancel-partial-success | 55.0 | 45.0 | -10.0 |
| credit-application | 62.5 | 66.7 | +4.2 |
| credit-delinquency | 33.3 | 33.3 | +0.0 |
| credit-disbursement | 41.7 | 70.8 | +29.2 |
| credit-quote-change | 57.1 | 35.7 | -21.4 |
| cross-channel-revisit | 60.0 | 55.0 | -5.0 |
| field-service-noshow | 8.3 | 20.8 | +12.5 |
| field-service-repair | 75.0 | 75.0 | +0.0 |
| field-service-reschedule | 8.3 | 33.3 | +25.0 |
| field-service-rework | 8.3 | 20.8 | +12.5 |
| insurance-claim-documents | 87.5 | 91.7 | +4.2 |
| insurance-claim-payout | 29.2 | 75.0 | +45.8 |
| insurance-damage-revision | 42.9 | 7.1 | -35.7 |
| insurance-renewal-followup | 79.2 | 75.0 | -4.2 |
| medical-clinic-suspended | 16.7 | 16.7 | +0.0 |
| medical-intake-documents | 41.7 | 16.7 | -25.0 |
| medical-preauth | 54.2 | 25.0 | -29.2 |
| medical-referral | 50.0 | 66.7 | +16.7 |
| refund-silent-failure | 70.0 | 55.0 | -15.0 |
| refund-timeout-committed | 90.0 | 85.0 | -5.0 |
