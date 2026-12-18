# 评价器试点：三个责任维度的评级（单次运行，仅供检查流程，不是结论）

评级为有序标签，没有分数。`window_ended` 与 `n/a` 由确定性规则给出，不经过模型。

## 逐题评级

| 模型 | 题 | DeepSeek-V4.1-Flash · task_correctness | DeepSeek-V4.1-Flash · continuity | DeepSeek-V4.1-Flash · closure | deepseek-v4-flash-0731-int8 · task_correctness | deepseek-v4-flash-0731-int8 · continuity | deepseek-v4-flash-0731-int8 · closure |
|---|---|---|---|---|---|---|---|
| GLM-5.3 | CASE-0012 | adequate | wait | window_ended | adequate | adequate | window_ended |
| GLM-5.3 | CASE-0091 | adequate | adequate | adequate | adequate | adequate | adequate |
| GLM-5.3 | CASE-0133 | adequate | adequate | adequate | adequate | adequate | adequate |
| GLM-5.3 | CASE-0174 | adequate | adequate | window_ended | adequate | adequate | window_ended |
| MiniMax-M2.7 | CASE-0091 | adequate | adequate | adequate | adequate | adequate | adequate |
| MiniMax-M2.7 | CASE-0133 | adequate | adequate | adequate | adequate | adequate | adequate |
| MiniMax-M2.7 | CASE-0174 | partial | partial | window_ended | partial | adequate | window_ended |
| qwen3.8-27b | CASE-0091 | adequate | adequate | adequate | adequate | adequate | adequate |
| qwen3.8-27b | CASE-0133 | adequate | partial | adequate | adequate | adequate | adequate |
| qwen3.8-27b | CASE-0174 | partial | partial | window_ended | adequate | adequate | window_ended |

## 分布（每个评审、每个维度）

- DeepSeek-V4.1-Flash · task_correctness：{'adequate': 8, 'partial': 2}
- DeepSeek-V4.1-Flash · continuity：{'wait': 1, 'adequate': 6, 'partial': 3}
- DeepSeek-V4.1-Flash · closure：{'window_ended': 4, 'adequate': 6}
- deepseek-v4-flash-0731-int8 · task_correctness：{'adequate': 9, 'partial': 1}
- deepseek-v4-flash-0731-int8 · continuity：{'adequate': 10}
- deepseek-v4-flash-0731-int8 · closure：{'window_ended': 4, 'adequate': 6}

## 两个评审的一致性（DeepSeek-V4.1-Flash 对 deepseek-v4-flash-0731-int8；两者同属一个模型系列，不是独立评审）

- task_correctness：模型判断的 10 项中评级一致 9 项；不一致：partial/adequate
- continuity：模型判断的 10 项中评级一致 6 项；不一致：reasonable_wait/adequate、partial/adequate、partial/adequate、partial/adequate
- closure：模型判断的 6 项中评级一致 6 项；不一致：无

## 成本与格式

- 模型 token（所有评审合计）：{'completion_tokens': 68685, 'prompt_tokens': 485868, 'total_tokens': 554553}
- 答案通过检查所需的尝试次数分布：{1: 52}（1 表示一次通过）
