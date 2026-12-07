# Case Ledger v2 development run (before the method freeze): primary model, E0/E2/E3, dev seeds 400-409, Poll and Push.
# Smoke test passed 12-05 (4/4, runs/dev-ledger/smoke); this runs the full dev set.
cd ~/projects/CaseLifecycleBench-67b12e1
PY=~/miniconda3/envs/rift-gpu/bin/python
OUT=runs/dev-ledger
LOG=$OUT/streams.log
mkdir -p $OUT
if [ -f /dev/shm/clb-dev.k ]; then
  export CASE_LIFECYCLE_API_KEY=$($PY -c "print(open('/dev/shm/clb-dev.k', encoding='utf-8-sig').read().strip())")
  rm -f /dev/shm/clb-dev.k
fi
[ -n "$CASE_LIFECYCLE_API_KEY" ] || { echo "$(date '+%F %T') no key, stopping" >> $LOG; exit 1; }
export CLB_COMMIT=67b12e1 CASE_LIFECYCLE_API_BASE=http://10.130.138.46:8010/v1 PYTHONUTF8=1
export no_proxy=10.130.138.46,127.0.0.1,localhost NO_PROXY=10.130.138.46,127.0.0.1,localhost
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
MODEL=dashscope/qwen3.7-plus
DEV="400 401 402 403 404 405 406 407 408 409"

batch() {  # stream workers [args]
  local stream=$1 workers=$2; shift 2
  echo "$(date '+%F %T') start $stream" >> $LOG
  $PY scripts/run_group_batch.py --output $OUT/$stream --model $MODEL --user-model $MODEL --workers $workers "$@" \
    >> $OUT/$stream.out.txt 2>> $OUT/$stream.err.txt
  echo "$(date '+%F %T') end $stream" >> $LOG
}
batch E3 8 --groups E3 --seeds $DEV &
batch E2 6 --groups E2 --seeds $DEV &
batch E0 6 --groups E0 --seeds $DEV &
wait
echo "$(date '+%F %T') dev run finished" >> $LOG

