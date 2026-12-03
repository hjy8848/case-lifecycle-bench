#!/usr/bin/env bash
# First batch (benchmark freeze): run in tmux on a lab host from a `git archive` copy of the tagged commit.
#   CLB_COMMIT=<commit> bash scripts/run_batch1.sh
# The gateway key is read once from /dev/shm/clb-b1.k (written over ssh stdin, umask 077) and the file is removed.
# Results: runs/batch1/<stream>/r<k>/<group>/*.json; reruns reuse finished files, so the script can be restarted.
cd "$(dirname "$0")/.."
PY=${PY:-~/miniconda3/envs/rift-gpu/bin/python}
if [ -f /dev/shm/clb-b1.k ]; then
  export CASE_LIFECYCLE_API_KEY=$($PY -c "print(open('/dev/shm/clb-b1.k', encoding='utf-8-sig').read().strip())")
  rm -f /dev/shm/clb-b1.k
fi
[ -n "$CASE_LIFECYCLE_API_KEY" ] || { echo "no key"; exit 1; }
export CASE_LIFECYCLE_API_BASE=http://10.130.138.46:8010/v1 PYTHONUTF8=1
export no_proxy=10.130.138.46,127.0.0.1,localhost NO_PROXY=10.130.138.46,127.0.0.1,localhost
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
SIM=dashscope/qwen3.7-plus
TEST="300 301 302 303 304 305 306 307 308 309 390 391 392 393"
OUT=runs/batch1
mkdir -p $OUT

batch() {  # stream run model group workers [extra args]
  local stream=$1 r=$2 model=$3 group=$4 workers=$5; shift 5
  echo "$(date '+%F %T') start $stream r$r $model $group" >> $OUT/streams.log
  $PY scripts/run_group_batch.py --output $OUT/$stream/r$r --model $model --groups $group --workers $workers "$@" \
    >> $OUT/$stream.out.txt 2>> $OUT/$stream.err.txt
  echo "$(date '+%F %T') end $stream r$r" >> $OUT/streams.log
}

# The gateway key allows 100 requests per minute across all models together; one run in flight makes about
# 7 requests a minute, so about 14 runs in flight fill it. Phase 1 gives the whole budget to the main model's E0.
main_e0() { for r in 1 2 3; do batch main-E0 $r dashscope/qwen3.7-plus E0 14 --user-model $SIM --seeds $TEST; done; }
main_rest() {
  for r in 1 2 3; do batch main-E1 $r dashscope/qwen3.7-plus E1 4 --user-model $SIM --seeds $TEST; done
  batch simcontrol 1 dashscope/qwen3.7-plus E0 4 --user-model dashscope/kimi-k3 --seeds 300 301
  for r in 1 2 3; do batch main-E4 $r dashscope/qwen3.7-plus E0 4 --user-model $SIM --seeds 300 301 302 303 304 305 306 307 308 309 \
    --templates cancel-partial-success --wakes single; done
}
board() {  # model workers -- 12/3: leaderboard models run once (r1 only); see the change log
  local slug=${1//\//-}; slug=${slug//./-}
  batch "E0-$slug" 1 $1 E0 $2 --user-model $SIM --seeds $TEST
}

if [ "${PHASE:-restart}" = "first" ]; then
  main_e0  # done on 12/2; kept so the first launch can be reproduced
fi
# Phase A: the leaderboard's first run, workers weighted by what each model still has to do; the main model's E1
# continues on one worker. Phase B: once the leaderboard is done, E1, the simulator control and E4 get the budget.
( board huawei/GLM-5.3 5 & board dashscope/kimi-k3 4 & board dashscope/qwen3.8-max 2 &
  board dashscope/deepseek-v4.1-flash 1 & board dashscope/qwen3.6-35b-a3b 1 & wait ) &
BOARDS=$!
( for r in 1 2; do batch main-E1 $r dashscope/qwen3.7-plus E1 1 --user-model $SIM --seeds $TEST; done ) &
E1=$!
wait $BOARDS
kill $E1 2>/dev/null; pkill -u "$USER" -f "[r]un_group_batch.py --output $OUT/main-E1/"; sleep 5
echo "$(date '+%F %T') leaderboard first run finished; phase B" >> $OUT/streams.log
for r in 1 2 3; do batch main-E1 $r dashscope/qwen3.7-plus E1 13 --user-model $SIM --seeds $TEST; done
batch simcontrol 1 dashscope/qwen3.7-plus E0 13 --user-model dashscope/kimi-k3 --seeds 300 301
for r in 1 2 3; do batch main-E4 $r dashscope/qwen3.7-plus E0 6 --user-model $SIM --seeds 300 301 302 303 304 305 306 307 308 309 \
  --templates cancel-partial-success --wakes single; done
echo "$(date '+%F %T') batch 1 finished" >> $OUT/streams.log
