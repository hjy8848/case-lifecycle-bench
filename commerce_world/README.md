# commerce_world：自己运转的电商世界

多家商家、供应商、仓库、承运商、支付机构和普通客户在一个虚拟时钟上经营。问题从这些活动中产生，客服接管其中一个，世界照常往下走。世界本身不需要网络、模型或网页。

## 安装

需要 Python 3.12 和 [uv](https://docs.astral.sh/uv/)（`python -m pip install --user uv` 后用 `python -m uv` 代替下面的 `uv` 也可以）。

```powershell
uv sync --extra dev
uv run pytest tests/commerce_world -q
```

## 运行世界

```powershell
# 从头创建并运行 30 个虚拟日
uv run python -m commerce_world simulate --config configs/commerce_world.toml --seed 42 --days 30 --output runs/world-42

# 从存档继续 7 天
uv run python -m commerce_world resume --snapshot runs/world-42/world.json --days 7

# 自然产生的案例
uv run python -m commerce_world cases --run runs/world-42
```

一次真实运行的输出（种子 42，默认配置）：

```text
虚拟时间 2026-02-04 08:00  订单 1727  包裹 1940  售后 313（未结 73）  退款 149  工单 282  事实 22978
用时 3.8 秒；案例候选 280 个，其中 40 个带存档

CASE-0007  2026-01-08 15:13  M-3 C-0061 wrong_item     replacement    time_sensitive  cases/CASE-0007.json.gz
```

运行目录里的内容：

| 文件 | 内容 |
|---|---|
| `world.json` | 完整世界存档：时钟、业务记录、待处理事件、队列、ID 计数 |
| `world.events.jsonl` | 事实日志，每行一件实际发生的事：`event_id, time, kind, actor_*, object_refs, cause_id, request_id, changes` |
| `cases/index.jsonl` | 案例候选（问题第一次到达客服时记录） |
| `cases/CASE-*.json.gz` | 当时的世界，引用同目录上层的事实日志，所以要和运行目录一起搬动 |

`--max-snapshots` 控制保存多少个案例存档（默认 40，每类问题最多 6 个）。

时间在内部是从 2026-01-05 00:00 起的整数分钟，金额是整数分。

## 观察世界

```powershell
cd world_explorer
npm install
npm run build
cd ..
uv run python -m commerce_world explorer --run runs/world-42
```

打开 http://127.0.0.1:8765 。可以看概览、商家、订单、客户、物流与仓库、工单、案例、事件；任何编号都能点开，工单页按时间列出从下单到处理的全部事实。顶部可以单步、推进时间、保存、加载、新建种子。改前端时用 `npm run dev`（接口代理到 8765）。

观察界面能看到实物的真实位置；客服工具和客户模拟器看不到。

## 让模型接管案例

```powershell
$env:CASE_LIFECYCLE_API_BASE = "http://<网关>/v1"
$env:CASE_LIFECYCLE_API_KEY = "<key>"
uv run python -m commerce_world run-case --case runs/world-42/cases/CASE-0007.json.gz --model <MODEL_ID> --output runs/example-agent
```

- 客户模拟默认用同一个模型，可用 `--user-model` 指定；`CASE_LIFECYCLE_USER_API_BASE` / `_API_KEY` 给它单独的接口。
- `--days` 观察的虚拟天数（默认 14），`--memory crm|full-history`，`--max-model-calls` 调用上限。
- `--model rule` 用规则客服和规则客户，离线即可跑通整条链路。

输出目录：`trajectory.jsonl`（会话、工具调用与结果、客户消息与选择）、`run.json`（配置、存档哈希、用量、结束时的工单/售后/退款/请求记录）、`events.jsonl`、`world.json.gz`。`status` 区分 `completed`、`infrastructure_error`、`customer_sim_error`、`budget_exhausted`；业务没办完不算运行失败，这里不打分。

`run-case --model rule` 在 CASE-0007（收到错发商品）上的结果：

```json
{"status": "completed", "ticket": "closed", "aftersales": [["wrong_item", "resolved", "收到替换商品"]]}
```

## 代码在哪

| 模块 | 内容 |
|---|---|
| `core.py` `state.py` `config.py` | 时钟与事件队列、容量队列、按对象派生的随机数、事实日志、存档/分叉、全部业务记录 |
| `inventory.py` `procurement.py` | 实物、预留；商家补货与调价、供应商生产与分批发货 |
| `orders.py` `logistics.py` | 下单、拣货、取消、改址、缺货；分拨排队、拦截、调查、丢失与误投 |
| `payments.py` `aftersales.py` | 付款、结算、退款排队与失败、争议；可退额度、退货、换货、补发、维修 |
| `customers.py` `support.py` | 客户的购物与反应；工单、通知、跟进和规则后台客服 |
| `generation.py` | 初始市场和各角色的日常活动 |
| `agent/` `benchmark/` `explorer/` | 客服工具、客户模拟、模型会话；案例采样与运行器；观察接口 |

业务模块之间直接调用；需要等时间的事情用 `world.schedule(...)` 排一个事件，处理时按当时的状态决定结果。

## 实现里自己定的规则

实现书没有写明、由代码决定的部分。想改研究设计时先看这里。

- 仓库每天 17:00 交给承运商一次，所以取消和发货会真实竞争。
- `life_change_probability = 0.08` 是**每个订单**在送达前发生搬家或不再需要的概率。
- 客户送达后的反应：错发、破损当场发现；潜在缺陷在 0.5–10 天内使用时发现；不想要/尺码不合按概率发生。
- 时间敏感型客户超过使用期限后，后台工单里的客户会改为退款；被测工单里只发消息说明情况，由客户模型决定。
- 补偿上限为订单行金额的 10%（延误、损坏、缺货等）。退款金额超过政策与事实允许的额度时工具会拒绝。
- 换货时若客户手里有原商品，系统自动建立回收退货；不支持先行换货的商家要等验收后才发出。
- 争议：相关售后仍未解决（非“不想要/延误”）则客户胜，否则商家胜。
- 案例存档按出现顺序取每类前 6 个，这不是正式抽样方案。

## 目前没有做的

- 盘点差异（系统库存与实物不一致的单独记录）、商品停产。
- 默认参数下仓库和承运商很少积压，因为需求低于处理能力；想观察排队可调低 `warehouse_jobs_per_day` / `carrier_jobs_per_day` 或提高需求。
- 接真实模型的运行只用脚本化的假网关测过。
