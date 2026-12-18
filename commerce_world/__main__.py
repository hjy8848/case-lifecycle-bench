"""Command line: simulate, resume, cases, explorer, run-case."""

import argparse
import json
import sys
import time
from pathlib import Path

from .benchmark.sampling import Sampler, read_index
from .config import load_config
from .core import DAY, World, fmt
from .generation import create_world

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "configs" / "commerce_world.toml"


def overview(world: World) -> str:
    s = world.s
    open_cases = sum(a.status == "open" for a in s.aftersales.values())
    return (f"虚拟时间 {fmt(world.now)}  订单 {len(s.orders)}  包裹 {len(s.parcels)}  售后 {len(s.aftersales)}"
            f"（未结 {open_cases}）  退款 {len(s.refunds)}  工单 {len(s.tickets)}  事实 {len(world.log)}")


def _run(world: World, days: float, run_dir: Path, max_snapshots: int, sample_from: int) -> None:
    sampler = Sampler(run_dir, max_snapshots, start_day=sample_from)
    world.after_event.append(sampler)
    started = time.time()
    world.advance_to(world.now + int(days * DAY))
    world.after_event.remove(sampler)
    world.save(run_dir / "world.json")
    sampler.write_index()
    saved = sum(1 for row in sampler.rows if row["snapshot"])
    print(overview(world))
    print(f"用时 {time.time() - started:.1f} 秒；案例候选 {len(sampler.rows)} 个，其中 {saved} 个带存档")
    print(f"存档 {run_dir / 'world.json'}\n日志 {run_dir / 'world.events.jsonl'}")


def main(argv=None) -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m commerce_world")
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("simulate", help="创建世界并运行")
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    p.add_argument("--seed", type=int)
    p.add_argument("--days", type=float, default=30)
    p.add_argument("--output", default="runs/world")
    p.add_argument("--max-snapshots", type=int, default=56)
    p.add_argument("--sample-from", type=int, default=14, help="从第几天开始保存题目存档")

    p = commands.add_parser("resume", help="从存档继续运行")
    p.add_argument("--snapshot", required=True)
    p.add_argument("--days", type=float, default=7)
    p.add_argument("--output", help="默认写回存档所在目录")
    p.add_argument("--max-snapshots", type=int, default=56)
    p.add_argument("--sample-from", type=int, default=14)

    p = commands.add_parser("cases", help="查看自然产生的案例")
    p.add_argument("--run", required=True)
    p.add_argument("--all", action="store_true", help="包括没有存档的候选")

    p = commands.add_parser("explorer", help="启动 World Explorer")
    p.add_argument("--run", help="运行目录；省略时新建一个世界")
    p.add_argument("--port", type=int, default=8765)

    p = commands.add_parser("run-case", help="让模型接管一个案例")
    p.add_argument("--case", required=True)
    p.add_argument("--model", required=True, help="模型 ID；rule 表示离线规则客服")
    p.add_argument("--user-model", help="客户模拟模型，默认与 --model 相同")
    p.add_argument("--output", required=True)
    p.add_argument("--days", type=float, help="观察的虚拟天数；默认用题目自带的值")
    p.add_argument("--memory", choices=["crm", "full-history"], default="crm")
    p.add_argument("--max-model-calls", type=int, default=300)

    args = parser.parse_args(argv)
    if args.command == "simulate":
        world = create_world(load_config(args.config), args.seed)
        run_dir = Path(args.output)
        (run_dir / "cases" / "index.jsonl").unlink(missing_ok=True)
        _run(world, args.days, run_dir, args.max_snapshots, args.sample_from)
    elif args.command == "resume":
        source = Path(args.snapshot)
        _run(World.load(source), args.days, Path(args.output or source.parent), args.max_snapshots,
             args.sample_from)
    elif args.command == "cases":
        rows = [r for r in read_index(args.run) if args.all or r["snapshot"]]
        for row in rows:
            print(f"{row['case_id']}  {row['moment']:<18} {row['time_text']}  {row['merchant_id']} {row['customer_id']} "
                  f"{row['initial_issue']:<14} {row['initial_goal']:<14} {row['profile']:<15} {row['snapshot'] or '-'}")
        print(f"共 {len(rows)} 个")
    elif args.command == "explorer":
        from .explorer.api import serve
        serve(args.run, args.port)
    else:
        from .benchmark.runner import run_case
        summary = run_case(args.case, args.model, args.output, args.user_model, args.days, args.memory,
                           args.max_model_calls)
        print(json.dumps({"status": summary["status"], "error": summary["error"], "ended_at": summary["ended_at"],
                          "ticket": summary["final"]["ticket"]["status"],
                          "aftersales": [(a["issue"], a["status"], a["resolution"])
                                         for a in summary["final"]["aftersales"]],
                          "output": args.output}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
