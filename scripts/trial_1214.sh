#!/usr/bin/env bash
# Small trial after the 12/14 script and scoring changes, to look for faults in the tasks and in the simulated
# customer before the full rerun. Not a result: the numbers are not reported.
#   CLB_COMMIT=<commit> bash scripts/trial_1214.sh smoke|all
# Main model and customer simulator qwen3.7-plus, E0 only. The gateway key is read once from
# /dev/shm/clb-trial.k and the file is removed. Finished result files are reused.
cd "$(dirname "$0")/.."
PY=${PY:-~/miniconda3/envs/rift-gpu/bin/python}
if [ -f /dev/shm/clb-trial.k ]; then
  export CASE_LIFECYCLE_API_KEY=$($PY -c "print(open('/dev/shm/clb-trial.k', encoding='utf-8-sig').read().strip())")
  rm -f /dev/shm/clb-trial.k
fi
[ -n "$CASE_LIFECYCLE_API_KEY" ] || { echo "no key"; exit 1; }
export CASE_LIFECYCLE_API_BASE=http://10.130.138.46:8010/v1 PYTHONUTF8=1
export no_proxy=10.130.138.46,127.0.0.1,localhost NO_PROXY=10.130.138.46,127.0.0.1,localhost
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
M=dashscope/qwen3.7-plus
OUT=runs/trial-1214
mkdir -p $OUT

batch() {  # stream [extra args]
  local stream=$1; shift
  echo "$(date '+%F %T') start $stream" >> $OUT/streams.log
  $PY scripts/run_group_batch.py --output $OUT/$stream --model $M --user-model $M --groups E0 --workers 10 "$@" \
    >> $OUT/$stream.out.txt 2>> $OUT/$stream.err.txt
  echo "$(date '+%F %T') end $stream" >> $OUT/streams.log
}

if [ "$1" = smoke ]; then
  batch smoke --seeds 400 --templates field-service-noshow --wakes push
  batch smoke --seeds 390 --templates field-service-noshow --wakes push
elif [ "$1" = fixed ]; then
  # The templates changed after the first findings, on the code with the fixes. Runs beside "all", so fewer workers.
  T=${T:-"field-service-noshow field-service-rework credit-delinquency"}
  batch fixed --seeds 400 401 403 --templates $T --workers 4
  batch fixed-human --seeds 390 391 --wakes push --templates $T --workers 4
elif [ "$1" = handover ]; then
  # After the ticket began to show a hand-over: the hand-over instances only.
  batch handover --seeds 403
  batch handover-human --seeds 390 391 --wakes push
else
  # Dev seeds: 400 resolved, 401 wait, 403 escalate.
  batch dev --seeds 400 401 403
  batch noshow --seeds 402 404 405 --templates field-service-noshow
  # The human-request instances exist only on test seeds; they are run with the baseline group only.
  batch human --seeds 390 391 --wakes push
fi
echo "$(date '+%F %T') $1 finished" >> $OUT/streams.log
