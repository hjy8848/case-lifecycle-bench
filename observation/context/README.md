# 两次模型实验的完整上下文

- 修改前：`../agent_runs/`（CASE-0036-partial 只有模型请求与回复）
- 修改后：`../agent_runs_v3/`（只跑了 CASE-0001、CASE-0012）
- `llm_agent.jsonl` / `llm_customer.jsonl`：每行一次模型调用，`messages` 是发给模型的全部内容（含系统提示），`response` 是完整回复（含思考内容），另有用量和耗时。
- `trajectory.jsonl` 工具调用与对话轨迹；`run.json` 最终状态；`events.jsonl.gz` 事件日志；`world.json.gz` 运行结束时的世界。
- `tool_definitions_before.json` / `_after.json`：随每次客服调用发送的工具定义。
- `snapshots/`：三个案例的初始存档；存档引用的事件日志是 `world.events.jsonl.gz`。
