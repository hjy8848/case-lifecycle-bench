"""Statistics of the human annotation.

    python scripts/audit_stats.py answers.json annotations/*.json [--disagreements out.csv]

answers.json is analysis/audit1215/key/answers.json; the annotation files are what the forms export.
Reports outcome agreement with the reference (Wilson 95% interval), agreement and Cohen's kappa
between annotators, and, for items whose gold_clauses are filled in, recall and precision of the
clauses the annotators marked as triggered. Every disagreement goes to a CSV whose last column a
person fills with: 标准答案错 / Policy 有歧义 / 标注者看漏. Run again with --classified to count them.
"""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path


def wilson(k, n, z=1.959964):
    if not n:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5 / (1 + z * z / n)
    return centre - half, centre + half


def kappa(pairs):
    n = len(pairs)
    if not n:
        return None
    observed = sum(a == b for a, b in pairs) / n
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(left[c] * right[c] for c in left) / n ** 2
    return None if expected == 1 else (observed - expected) / (1 - expected)


def triggered(annotation):
    return {int(m[1]) for key, value in annotation.items()
            if (m := re.fullmatch(r"c(\d+)_triggered", key)) and value == "yes"}


def proportion(k, n):
    if not n:
        return "n=0"
    low, high = wilson(k, n)
    return f"{k}/{n} = {k / n:.1%}（95% {low:.1%}–{high:.1%}）"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("answers")
    parser.add_argument("annotations", nargs="*")
    parser.add_argument("--disagreements")
    parser.add_argument("--classified")
    args = parser.parse_args()
    if args.classified:
        rows = list(csv.DictReader(open(args.classified, encoding="utf-8-sig")))
        print(Counter(row["类别"] or "未归类" for row in rows))
        return
    key = json.loads(Path(args.answers).read_text(encoding="utf-8"))
    by_item = defaultdict(dict)
    for path in args.annotations:
        row = json.loads(Path(path).read_text(encoding="utf-8"))
        by_item[row["id"]][row["annotator"]] = row

    agree = total = hit = gold_n = marked_n = 0
    pairs = defaultdict(list)
    disagreements = []
    for item, rows in sorted(by_item.items()):
        gold = key[item]
        for who, row in rows.items():
            outcome = row.get("outcome", "")
            total += 1
            agree += outcome == gold["outcome"]
            if outcome != gold["outcome"]:
                disagreements.append({"题目": item, "标注人": who, "标注结局": outcome, "标准结局": gold["outcome"],
                                      "备注": row.get("notes", ""), "类别": ""})
            if gold.get("gold_clauses") is not None:
                want, got = set(gold["gold_clauses"]), triggered(row)
                hit += len(want & got)
                gold_n += len(want)
                marked_n += len(got)
        for a, b in combinations(sorted(rows), 2):
            pairs[a, b].append((rows[a].get("outcome"), rows[b].get("outcome")))

    print("结局与标准答案一致：", proportion(agree, total))
    for (a, b), both in pairs.items():
        value = kappa(both)
        print(f"{a} 与 {b}：一致 {proportion(sum(x == y for x, y in both), len(both))}，"
              f"kappa = {'无法计算' if value is None else round(value, 3)}")
    print("责任条款召回率：", proportion(hit, gold_n))
    print("责任条款精确率：", proportion(hit, marked_n))
    if args.disagreements and disagreements:
        with open(args.disagreements, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(disagreements[0]))
            writer.writeheader()
            writer.writerows(disagreements)
        print(len(disagreements), "处分歧写到", args.disagreements)


if __name__ == "__main__":
    main()
