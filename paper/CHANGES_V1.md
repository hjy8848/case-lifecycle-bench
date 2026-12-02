# 改稿 v1（12/3）：任务书第 1、2 步

PDF：`paper/main.pdf`。正文（到 Conclusion）6 页，加上第 5.4 节和第 7 节的占位共约 6.3 页，8 页以内；没有改字号、行距、页边距。待补的地方统一用 `[PENDING: …]` 标记（宏 `\pending{}`），全文搜索 PENDING 即可。

## 做了什么

**数字**：正文里的每个数字都是宏，由 `scripts/paper_assets.py` 从 `analysis/batch1/main-E0.stats.json`（scoring-v2，即冻结后修复的评分，代码 commit 41f63ff，git tag `scoring-v2`）生成。`paper/NUMBERS.md` 列出每个宏的值和它在统计文件里的键。置信区间是按题 bootstrap 的 95% 区间（2000 次，同一道题的所有运行一起抽）。

**结构**：按任务书改成 9 节加 Limitations、Ethics Statement（各自单独一节）。新增 §4 Experimental Setup（一段文字加模型表）和 §9 Conclusion。§2 的五个组成部分压成一句话，并加了承上启下的一句（2×2 只管跨时间的错，单次对话的错在 §5 分开报告）。

**图**：
- 图 1：用 TikZ 重画，行距收紧，表头 "Agent that closed on Monday" 改为 "Closed on Monday"，不再折行。
- 图 2、图 3：重画成两张半宽图并排放，字号不低于 8pt。
- 图 5：单栏，按领域，带置信区间，图注第一句写 49.2%。
- 图 6：(a) 三种结局，去掉 All；(b) 分三组：跨时间的四类、单次对话的错、两个方向都可能错的时机。
- 图 7（账本）：重画成单栏。
- 多模型图、图 9、图 10：空框占位。
- 颜色：对话成功一律用空心灰色，履责一律用实心深灰，全文不换；绿色只用于 entitlement 和账本。

**表**：表 1 压成单栏。主结果表的 E0 主模型一行已填（Poll 48.3、Push 45.9、对话成功 70.8、错误结案 10.2）。附录逐模板表填了真实数据，加了 95% 区间、Pass³ 和不安全动作率。新增附录 B：评分审计表（7 个检查，每个一行：问题、对应的 Policy 原句、修复前后的通过率）和各领域修复前后对照。

**相关工作**：扩到六段，每段最后一句写"我们的区别"，引用从 14 篇增加到 37 篇。补了 ABCD、MultiWOZ、SGD、对话状态追踪、ToolSandbox、AppWorld、AgentBench、WebArena、ToolLLM、MemGPT、Generative Agents、MemoryBank、Lost in the Middle、前瞻记忆（Einstein & McDaniel）、承诺（Cohen & Levesque、Singh），以及用户模拟器和 LLM 裁判。核实结果在 `paper/REFERENCES_CHECK.md`。改了三条：HAL 和 PM-Bench 已发表（ICLR 2026、COLM 2026），LongMemEval-V2 已在 ICML 2026。有几条的作者名单还需要对照 PDF 核实：PRO-MEMORY；TriggerBench 的最后一位作者；AgentBench、ToolLLM、ToolSandbox 暂时写成前几位作者加 et al.。

**附录 A**：删掉了内部用语（"Retail currently generates…"、"calls a session start a wake"）。改写了协议部分：两次冻结、种子、条件表；术语表里去掉了 wake。

## 12/3 补充：图 5 换成核心图

图 5 换成从"对话怎么结束"到"有没有履责"的流向图（`generated/fig_core.tex`）。图注第一句：客户满意几乎预测不了活有没有做完。

- 每次对话都满意的 606 次运行里，298 次（49.2%，95% 区间 43.4–55.2）没有履责。
- 这些运行的履责率是 50.8%，只有部分对话满意的 759 次是 47.2%，差值的 95% 区间是 −4.7 到 11.6 个点，包含 0。

原来按领域画的图移到附录 D（图 11），§5.1 改为引用它。之后的多模型图沿用附录这张图的画法：每个模型一行，两个点加连线。

## 需要你决定或知道的（共 9 条）

1. **"能办完的案子履责最低"只领先 2.2 个点。** Resolve 40.3%，Escalate 42.5%，两个置信区间重叠。真正稳的是"差距最大"：Resolve 差 36.8 点，Escalate 23.5 点，Wait 3.5 点。按你的稿子我保留了 "the highest conversation success and the lowest fulfilment"，这句字面上是对的。要不要改成以差距为主？
2. **Poll 和 Push 的数字按 scoring-v2 重算过了。** 现在是 48.3% 对 45.9%（冻结版是 49.3% 对 46.0%），方向不变，配对检验 p = 1.00，叙事不用改。
3. **图 6(b) 的图注被我改了。** 我原来写的是"跨时间的错是少数"，查数据后发现不对：失败的运行里，51.7% 有跨时间的错，63.0% 有单次对话的错，只有跨时间错的占 21.6%。现在图注和 §5 都按这组数写，"两层"的说法仍然成立。
4. **编号变化。** 多模型图插在第 5 节，所以账本图变成图 8，记忆图和消融图变成图 9、图 10。实验设置里的模型表变成表 2，主结果表变成表 3。按首次引用的顺序，这样排是对的。
5. **2×2 四类的顺序**：我统一用了图 2 的读法，"omission, false completion, duplication, premature action"，摘要、正文、图 6、图 10 占位都是这个顺序。你给的参考摘要是另一个顺序（omission, premature action, duplication, false completion），要换的话我全文一起换。
6. **图 4 还是原来的 PDF**，里面写着 "+ 2 supplemental cases"。这句对零售模板不准，零售模板没有附加题。我在图注里写清楚了附加题的构成，但图本身要改得有源文件，或者我用 TikZ 重画。
7. **T3 修复的口径**："取消"动作我只算了拦截请求（`cancel_fulfillment`），没有算 OMS 取消订单（`cancel_pending_order`）。原因是 Policy 规定的两步取消本来就以它开头，参考答案（Oracle）也是先取消订单、再查履约。
8. **重试次数**：任务书写的是"最多重试 3 次"，实际是每次调用最多重试 8 次，然后每次运行最多再重试 3 次。论文按实际写了。
9. **每次运行的总 token**：现在的结果文件里没有存 token 数。12/5 之后要么从网关日志算，要么补一次统计，表 3 的这一列暂时是 PENDING。

## 还没做的

- **第 3 步（12/5 之后）**：多模型图和 §5.4、表 3 的 E1 和第二个模型的 E0 两行、人工审计的一致率、换模拟器的对照、各模型的开销和失败率、模型版本和调用日期。
- **第 4 步（第二批之后）**：§7、图 9、图 10、方法部分的口径二选一、摘要最后一句。
- **ACL 清单里需要人来做的**：Responsible NLP Checklist、许可证、AI 工具使用说明（Ethics 里已标 PENDING）、匿名仓库链接、"第一页测试"和"审稿人测试"（需要找没参与过项目的人）。
