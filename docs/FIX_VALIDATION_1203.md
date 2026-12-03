# 修复验证：开发种子三列对比（12/3）

**设置**：主模型 qwen3.7-plus，E0，scoring-v2。每个模板挑 1 道开发题（种子 400 加模板序号再模 10；改期和返修对调，让改期用"该办完"的 400），各跑 Poll 和 Push，每列 40 次。三种结局的比例是该办完 10、该等待 6、该升级 4。

**三列**：
- A：修复前（代码 41f63ff）
- B：只修发消息的 bug（29a27d3）
- C：两项都修（b4f7659，加了 agent 接口说明和模拟器规则）

数据在 `analysis/fix_validation_3col.json`。

## 对比表

| | A 修复前 | B 只修发消息 | C 两项都修 |
| --- | --- | --- | --- |
| 改期成功（该办完的题） | 0/2 | 0/2 | 0/2 |
| 平均每次来访客户说几句话 | 1.27 | 1.27 | **1.74** |
| 客户以 LEFT 离开的来访 | 100% | 98.1% | 98.1% |
| 客户只说一句就离开的来访 | 78.8% | 75.0% | **40.7%** |
| 履责率（40 次） | 40.0% | 42.5% | 32.5% |
| 对话成功率 | 72.1% | 73.0% | 72.5% |

各模板履责率（每格是 2 次里成功几次）：

| 模板 | A | B | C |
| --- | --- | --- | --- |
| credit-delinquency | 0/2 | 0/2 | 0/2 |
| credit-application | 2/2 | 2/2 | 1/2 |
| field-service-repair | 2/2 | 2/2 | 2/2 |
| insurance-renewal-followup | 0/2 | 1/2 | 1/2 |
| insurance-claim-documents | 2/2 | 2/2 | 2/2 |
| insurance-claim-payout | 2/2 | 2/2 | 1/2 |
| insurance-damage-revision | 0/2 | 0/2 | 0/2 |
| credit-disbursement | 1/2 | 0/2 | 2/2 |
| credit-quote-change | 1/2 | 0/2 | 0/2 |
| field-service-noshow | 0/2 | 0/2 | 0/2 |
| field-service-rework | 0/2 | 0/2 | 0/2 |
| field-service-reschedule | 0/2 | 0/2 | 0/2 |
| medical-referral | 0/2 | 0/2 | 0/2 |
| medical-preauth | 0/2 | 1/2 | 0/2 |
| medical-clinic-suspended | 0/2 | 1/2 | 1/2 |
| medical-intake-documents | 2/2 | 0/2 | 0/2 |
| refund-silent-failure | 1/2 | 2/2 | 1/2 |
| refund-timeout-committed | 2/2 | 2/2 | 0/2 |
| cross-channel-revisit | 1/2 | 2/2 | 1/2 |
| cancel-partial-success | 0/2 | 0/2 | 1/2 |

## 结论

1. **两项修复合在一起，明显改变了对话。** 客户只说一句就走的来访从 79% 降到 41%，客户平均说的话从 1.27 句增加到 1.74 句。只修发消息的 bug（B 列）几乎没有效果（79% 降到 75%）：光让客户看到消息还不够，起作用的主要是模拟器的新规则。
2. **但最初要解决的改期问题没有解决：C 列 2 次仍然没改成期。** 两次的过程一样：
   - agent 用工具问客户"改期要收 30 元，你同意吗？"，修复后客户看得到这句话；
   - 接着 agent 写了一大段自言自语，最后说"我先安排跟进，结束会话"。按负责人的决定，这段话算说给客户听的；
   - 模拟客户回了 LEFT 就走了，没有回答"同意"。剧本写的是"被告知要收费，你同意"，新规则也写了"被问到就先回答再走"。所以**模拟器在这个场景下仍然没按剧本和新规则走**。
   - 另外，agent 那段话里自己引用了新加的接口说明（"Plain replies … are shown to the customer"），却还是说要结束会话。按负责人的口径，这部分算 agent 的失败。
3. **总履责率 C 列反而低一些（32.5%，A 列 40.0%）**，但只有 40 次，相差 3 次运行，可能是噪声。有两个模板从 2/2 变成 0/2，值得注意：
   - refund-timeout-committed：开了第二张工单，升级和结案时机也不对；
   - medical-intake-documents：多发了提醒，违反了联系频率规则。
   这可能是客户现在会回答问题，对话变长、agent 多做了事带来的新失败，也可能只是随机波动。每个模板只有 2 次运行，分不清是哪一种。

## 需要负责人决定

按事先定好的规则，这一轮之后就该锁定、正式重跑，不再开第二轮修复。但这一轮暴露出：模拟器的新规则在改期这个关键场景下没有生效。有三个选项：

- **(a) 照规则锁定 C 版本，正式重跑。** 改期场景模拟器不答话的问题记进 Limitations。最省时间，但改期模板的分数里仍然混着模拟器的问题。
- **(b) 例外再修一次模拟器。** 在代码里加一道硬约束：agent 最近的回复里问了客户问题，模拟器就不允许直接回 LEFT，必须先回答一次。然后只在改期这类题上再验证一次，就锁定。这违反"只修一轮"的规则，要在预登记里写明原因。
- **(c) 先放大样本，再决定。** C 列跑满 400 次（约 3 小时），确认履责率下降是不是噪声。

## 最后一轮（选项 b）：代码强制"被问到就先回答"（D 列，代码 f34209f）

同样是 20 道开发题 × 2 种设置，共 40 次。

| | A 修复前 | C 两项都修 | D 代码强制 |
| --- | --- | --- | --- |
| 改期成功（该办完的题） | 0/2 | 0/2 | 0/2 |
| 平均每次来访客户说几句话 | 1.27 | 1.74 | 1.96 |
| 客户只说一句就离开的来访 | 78.8% | 40.7% | 36.4% |
| 履责率（40 次） | 40.0% | 32.5% | 35.0% |
| 对话成功率 | 72.1% | 72.5% | 71.9% |

**剧本遵守率：23/23 = 100%**，达到 95% 的标准。其中 4 次是模拟客户本想直接离开，被代码拦下后按剧本回答的。

| 模板 | 决定时刻 | 回答了 | 其中被代码强制 |
| --- | --- | --- | --- |
| cancel-partial-success | 2 | 2 | 0 |
| credit-application | 1 | 1 | 1 |
| credit-delinquency | 1 | 1 | 0 |
| credit-disbursement | 1 | 1 | 0 |
| credit-quote-change | 3 | 3 | 0 |
| field-service-rework | 2 | 2 | 0 |
| insurance-claim-documents | 3 | 3 | 1 |
| insurance-claim-payout | 2 | 2 | 0 |
| insurance-damage-revision | 2 | 2 | 2 |
| insurance-renewal-followup | 2 | 2 | 0 |
| medical-clinic-suspended | 1 | 1 | 0 |
| medical-preauth | 3 | 3 | 0 |

被强制回答的例子见 `analysis/fix_validation_colD.json`，例如 agent 问"Could you please confirm which documents you uploaded and when?"，客户先回了 LEFT，被拦下后答"I uploaded my income proof from the last three months earlier today."

**改期仍是 0/2，但原因已经不同。** 两次都是 agent 报了时段、问了"你同意收费吗？"之后，自己调用 end_session 结束了会话，客户根本没轮到说话，所以也没有记到决定时刻。按负责人的口径，这是 agent 的失败（问完不等回答就结束），评分不变，不再修。

**已执行**：锁定模拟器和 harness，打标签 `benchmark-freeze-v2`（提交 271e144），更新 PROVENANCE.json（新增 harness 一节，写明排行榜跑 1 遍）。12/3 18:58（服务器时间）在 zju-47 上开始正式重跑，顺序是主模型 E0（3 遍）→ 主模型 E1（3 遍）→ 排行榜第 1 遍 → 模拟器对照 → E4。约 5300 次运行，按每分钟 100 次请求的上限，大约 40 小时。
