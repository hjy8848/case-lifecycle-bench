#!/usr/bin/env bash
# A11: the runs after the benchmark freeze (v1.0). PREPARED, NOT STARTED: nothing here has a go-ahead, and the
# freeze (A10) must come first. Run it on a server only after the lead says so.
#
#   CLB_COMMIT=<frozen commit> bash scripts/run_v1.sh [stage ...]
#
# Stages, in the plan's order (all on the test seeds and the P7 / unchanged-review seeds):
#   main      main model E0, three runs (pass^3 and repeat spread)
#   board     the other five leaderboard models E0, one run each, then one more run each if compute allows (stage board2)
#   e3s       E3S v2.2.1 on the test set, one run
#   classify  offline numbers over all finished runs: scored rows, step limit, repeated hand-overs, customer sample
# Without arguments it only lists the stages and starts nothing; pass stage names to run them.
#
# The gateway key is read once from /dev/shm/clb-v1.k and the file is removed, as in run_batch1b.sh.
cd "$(dirname "$0")/.."
PY=${PY:-~/miniconda3/envs/rift-gpu/bin/python}
OUT=runs/v1
SIM=dashscope/qwen3.7-plus
MAIN=dashscope/qwen3.7-plus
TEST="300 301 302 303 304 305 306 307 308 309 390 391 392 393"
BOARD="huawei/GLM-5.3 dashscope/kimi-k3 dashscope/qwen3.8-max dashscope/deepseek-v4.1-flash dashscope/qwen3.6-35b-a3b"

if [ $# -eq 0 ]; then
  echo "stages: main board board2 e3s classify"; echo "(nothing started; pass stage names to run them)"; exit 0
fi

if [ -f /dev/shm/clb-v1.k ]; then
  export CASE_LIFECYCLE_API_KEY=$($PY -c "print(open('/dev/shm/clb-v1.k', encoding='utf-8-sig').read().strip())")
  rm -f /dev/shm/clb-v1.k
fi
export CASE_LIFECYCLE_API_BASE=http://10.130.138.46:8010/v1 PYTHONUTF8=1
export no_proxy=10.130.138.46,127.0.0.1,localhost NO_PROXY=10.130.138.46,127.0.0.1,localhost
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
mkdir -p $OUT

batch() {  # stream run model group workers
  echo "$(date '+%F %T') start $1 r$2" >> $OUT/streams.log
  $PY scripts/run_group_batch.py --output $OUT/$1/r$2 --model $3 --groups $4 --workers $5 --user-model $SIM --seeds $TEST \
    >> $OUT/$1.out.txt 2>> $OUT/$1.err.txt
  echo "$(date '+%F %T') end $1 r$2" >> $OUT/streams.log
}
slug() { local s=${1//\//-}; echo "E0-${s//./-}"; }

for stage in "$@"; do
  case $stage in
    main)    for r in 1 2 3; do batch main-E0 $r $MAIN E0 14; done ;;
    board)   for m in $BOARD; do batch $(slug $m) 1 $m E0 3; done ;;
    board2)  for m in $BOARD; do batch $(slug $m) 2 $m E0 3; done ;;
    e3s)     batch main-E3S 1 $MAIN E3S 14 ;;
    classify)
      # Offline numbers only (step limit, repeated hand-overs, customer sample). The A-F failure classes are not
      # automated: the earlier classification was done by reading trajectories, and that still has to be planned.
      $PY scripts/rescore_rows.py $OUT/*/r* > $OUT/rows.jsonl
      $PY scripts/validation_report.py $OUT/*/r* --out $OUT/report ;;
    *) echo "unknown stage $stage"; exit 2 ;;
  esac
done
