# B 线交接（12/15）

给接手 B1–B11 的同事。代码在分支 `casegraph`，目录 `case_lifecycle_bench/casegraph/`，今天已和 main 合并（冻结前第三批修订都在里面）。读完这一页再动手。

## 先记住三条底线

1. B 线不改任何 benchmark 文件（`case_lifecycle_bench/` 下 `casegraph/` 以外的东西）。要改动它们，找负责人，在 main 上改，再合并进来。
2. 方法只能用 agent 合法拿得到的信息：Policy 原文、工具返回、自己写的备注。不能用评分代码、标准答案、参考解（Oracle）、未来事件、没查询过的后台数据，也不能多叫醒或挪动叫醒。`tests/test_casegraph_b8.py` 里有机检；加代码前后都要跑。
3. 冻结之后 benchmark 不再动，论文数字来自 v1.0 的运行。B 线没有负责人的明确同意，不对真实模型跑任何测试集种子（`casegraph/run.py` 会拒绝，除非设 `CASEGRAPH_FROZEN`）。

## 谁已经做了什么

| 项 | 状态 | 在哪里 |
|---|---|---|
| B1 YAML 格式 | 做完 | `spec.py`，字段见总纲“CaseGraph 设计” |
| B2 4 个原型图 | **只是草稿，需要重做** | `graphs/*.yaml` |
| B3 校验器 | 做完 | `validate.py`；结果在 `analysis/casegraph/<模板>.json` |
| B4 运行时 | 做完 | `runtime.py` |
| B5 agent 接口 | 做完 | `agent.py`（唤醒状态说明、`query_graph`、`add_commitment`） |
| B6 运行时检查 | 做完 | `agent.py` 的 `wrap(..., block=, end_check=, cap=2)` |
| B7 实验组 | 做完 | `groups.py`（B0、B1、B1-P、B2、B3、M1、M2），`run.py` 是 runner |
| B8 公平性测试 | 做完 | `tests/test_casegraph_b8.py` |
| B9 分析 | 做完 | `analyze.py` |
| B10 预注册 | 草稿 | `docs/PREREGISTRATION_DRAFT.md` |
| B11 相关工作 | 做完，但**每篇只读了前约 4 万字符** | `docs/RELATED_WORK.md` |

没有任何一步对真实模型跑过。`tests/test_casegraph_run.py` 用桩网关把 7 个组完整跑通过一遍，只证明流程是通的。

## 最该先做的两件事

**1. 重新起草 B2 的 4 张图。** 现在的 4 张图是我起草的，而我当时已经看过评分代码和 303 题的结果，这违反底线 2 的精神，所以只能当开发用的草稿。重新起草的办法：由没有读过 `evaluation.py`、各模板评分函数、`policy_conditions.py`、参考解的人（或只给 Policy 原文的大模型）起草，交给负责人人工审核。起草者只许看 Policy 原文和工具说明。

4 个原型模板：

- `field-service-repair`：时限（零件在途满 120 小时转采购）。
- `refund-timeout-committed`：复查与状态。
- `credit-quote-change`：**有依赖失效**（报价被修订，旧同意作废）。负责人 12/15 确认就用这一个。
- `insurance-claim-payout`：以转人工为主（归属变化）。

重新起草后，用 `python -m case_lifecycle_bench.casegraph.validate <模板>` 重跑一遍：格式、来源（每条规则要有 source）、Policy 覆盖率、参考解回放零拦截零提醒、反例触发率。

**2. 预注册（B10）要在冻结后、开跑前提交。** 草稿里“有依赖失效”的模板名单是只看 Policy 原文定的：credit-quote-change、insurance-damage-revision、insurance-renewal-followup。要改，改草稿，不要看结果再改。

## 已知的坑和没做完的

- 运行时只做了一件“失效传播”：报价变更（`track: quote.version`）。其他模板的失效传播没做。
- `deadline_rule`（“最近截止时间前必须排好复查”）默认关。原因：Policy 没写这条；打开后参考解在退款模板里被提醒了 4/20 次。要不要开，等负责人定。
- 会话结束检查靠“重跑会话并附提醒”（因为 `model_agent` 属于 benchmark 文件，B 线不能改）。每个会话最多拒绝/提醒 2 次，之后放行并记日志。
- 赔付图的“disagreements”有 6 处，没有查原因。
- 4 张图的 Policy 覆盖率只有 11/30、5/33、9/26、9/24。很多规则没编进图（`not_compiled`），这是故意的：只编程序能确定的状态、时限和资格。
- RELATED_WORK 里的数字和局限，引用前回原文核对；“SABER”有两篇，读的是 Amazon 的 2512.07850，另一篇是 2606.01317，要不要换，问负责人。

## 日程里属于 B 线的

- 12/20 前：B10 预注册提交（冻结之后）。
- 12/20–12/22：在 v1.0 开发集上跑 B1、B3、M1、M2 各 3 次，先 4 个原型模板。**这一步要负责人说“开始”才跑。**
- 12/22：去留判断。

## 怎么跑测试

```powershell
python -m unittest discover -s tests -q
```

557 个测试，应全部通过。想只看 B 线：`python -m unittest tests.test_casegraph tests.test_casegraph_b8 tests.test_casegraph_analyze tests.test_casegraph_run`。

需要 PyYAML。
