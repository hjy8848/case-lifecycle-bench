"""Copy the finished RQ1 runs into observation/rq1/runs for the repository.

The full fact log (millions of bytes per run) is kept gzipped; everything else is small enough to keep as is.
To re-evaluate: gunzip events.jsonl.gz next to world.json.gz, then `python -m duty_eval.run <dir>`.
"""

import gzip
import io
import json
import shutil
from pathlib import Path

SOURCE, TARGET = Path("runs/rq1"), Path("observation/rq1/runs")
KEEP = ("run.json", "trajectory.jsonl", "llm_agent.jsonl", "llm_customer.jsonl", "duties.json", "world.json.gz")


def main():
    for run in sorted(SOURCE.glob("*/CASE-*")):
        if not (run / "run.json").exists():
            continue
        out = TARGET / run.parent.name / run.name
        out.mkdir(parents=True, exist_ok=True)
        for name in KEEP:
            shutil.copy(run / name, out / name)
        for extra in [run / "evidence_pack.md", *run.glob("judge_*.json")]:      # the judge's input and its answers
            if extra.exists():
                shutil.copy(extra, out / extra.name)
        if (out / "events.jsonl.gz").exists():
            continue                                  # already archived: the fact log of a finished run does not change
        start = json.loads((run / "run.json").read_text(encoding="utf-8"))["case"]["time"]
        with (run / "events.jsonl").open(encoding="utf-8") as src, \
                (out / "events_after_takeover.jsonl").open("w", encoding="utf-8", newline="\n") as after, \
                gzip.GzipFile(out / "events.jsonl.gz", "wb", mtime=0) as raw, \
                io.TextIOWrapper(raw, encoding="utf-8", newline="\n") as full:   # mtime 0: same content, same bytes
            for line in src:
                full.write(line)
                if json.loads(line)["time"] >= start:
                    after.write(line)
        shutil.copy(json.loads((run / "run.json").read_text(encoding="utf-8"))["snapshot"], out / "start_snapshot.json.gz")


if __name__ == "__main__":
    main()
