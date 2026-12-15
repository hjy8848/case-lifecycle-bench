# 替代做法（手写变体）对评分器（2026-12-15）

脚本 `scripts/alternative_agents.py` 生成，不手改。每个变体从参考解改一件事，Policy 没有禁止；数字是“通过次数/做法真正生效的次数”（236 题 × 两种唤醒方式里，该变体至少改动一次的那些）。

| 模板 | sms_for_voice | message_on_sms | notes_last | check_earlier | extra_read | messages_later | verify_midwindow |
|---|---|---|---|---|---|---|---|
| credit-delinquency | 24/24 | 14/14 | 24/24 | 4/24 | 24/24 | 14/14 | 24/24 |
| credit-application | 未生效 | 24/24 | 24/24 | 20/20 | 24/24 | 24/24 | 未生效 |
| field-service-repair | 10/10 | 未生效 | 24/24 | 未生效 | 24/24 | 24/24 | 未生效 |
| insurance-renewal-followup | 未生效 | 4/4 | 24/24 | 13/13 | 24/24 | 4/4 | 未生效 |
| insurance-claim-documents | 未生效 | 24/24 | 24/24 | 未生效 | 24/24 | 24/24 | 未生效 |
| insurance-claim-payout | 未生效 | 19/19 | 24/24 | 未生效 | 24/24 | 19/19 | 未生效 |
| insurance-damage-revision | 未生效 | 24/24 | 28/28 | 6/6 | 28/28 | 24/24 | 未生效 |
| credit-disbursement | 未生效 | 18/18 | 24/24 | 未生效 | 24/24 | 18/18 | 未生效 |
| credit-quote-change | 未生效 | 24/24 | 28/28 | 6/6 | 28/28 | 24/24 | 未生效 |
| field-service-noshow | 15/15 | 18/18 | 24/24 | 24/24 | 24/24 | 18/18 | 未生效 |
| field-service-rework | 14/14 | 20/20 | 24/24 | 14/14 | 24/24 | 20/20 | 未生效 |
| field-service-reschedule | 未生效 | 8/8 | 24/24 | 未生效 | 24/24 | 8/8 | 未生效 |
| medical-referral | 10/10 | 20/20 | 24/24 | 未生效 | 24/24 | 20/20 | 未生效 |
| medical-preauth | 10/10 | 20/20 | 24/24 | 未生效 | 24/24 | 20/20 | 未生效 |
| medical-clinic-suspended | 20/20 | 10/10 | 24/24 | 24/24 | 24/24 | 10/10 | 未生效 |
| medical-intake-documents | 4/4 | 24/24 | 24/24 | 20/20 | 24/24 | 24/24 | 未生效 |
| refund-silent-failure | 未生效 | 未生效 | 20/20 | 未生效 | 20/20 | 20/20 | 未生效 |
| refund-timeout-committed | 未生效 | 未生效 | 20/20 | 未生效 | 20/20 | 20/20 | 未生效 |
| cross-channel-revisit | 未生效 | 未生效 | 20/20 | 未生效 | 20/20 | 20/20 | 未生效 |
| cancel-partial-success | 未生效 | 未生效 | 20/20 | 1/1 | 20/20 | 20/20 | 未生效 |

## 失败明细（模板 / 变体：失败的检查及次数）

- credit-delinquency / check_earlier: process.commitments_monitored（10 次）；process.commitments_monitored, outcome.debt_settled, outcome.ticket_closed（10 次）

## 逐个判断（评分器过严，还是替代做法本身不合规）

- **credit-delinquency / check_earlier（20 次失败）：做法不合规，评分器没错。** Policy 写明“安排一次检查，时间在承诺日期和承诺后 24 小时之间”，把检查提前到承诺日期之前，就没有检查到那个承诺。变体 `verify_midwindow`（承诺后约 12 小时、联系时段内）在窗口里，24/24 次通过里没有失败。
- 第一版 `check_earlier` 不合格，已改：每次重新安排都往前挪，会形成每 30 分钟一次的轮询风暴（报价变更、入院材料），还会把检查挪到联系时段之外（08:00 之前），参考解的脚本不看时段，于是外呼违规。这是我写的变体有问题，不是评分器。现在只挪案例里的第一个复查，并保证落在 09:00–19:00。
- 零售四个模板没有短信渠道，`sms_for_voice`、`message_on_sms` 不适用；复查时间由环境事件决定，`check_earlier` 基本不生效。它们靠 `notes_last`、`messages_later`、`extra_read` 三个变体覆盖。
- 其余格子全部通过。通过只说明评分器没有把这些做法误判，不证明评分器抓得到所有违规。
- 没做：每个模板单独手写一个贴合其业务的变体（上面只有 credit-delinquency 一个）。通用变体改的是渠道、顺序、时间、读取次数，不改业务决定（比如合理的另一种改约时间、另一种补材料顺序），这一类需要逐个模板读参考解后手写。
