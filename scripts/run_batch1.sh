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
board() {  # model workers
  local slug=${1//\//-}; slug=${slug//./-}
  for r in 1 2 3; do batch "E0-$slug" $r $1 E0 $2 --user-model $SIM --seeds $TEST; done
}

main_e0
main_rest &
board dashscope/qwen3.8-max 2 & board dashscope/kimi-k3 2 & board dashscope/deepseek-v4.1-flash 2 &
board huawei/GLM-5.3 2 & board dashscope/qwen3.6-35b-a3b 2 &
wait
echo "$(date '+%F %T') batch 1 finished" >> $OUT/streams.log
