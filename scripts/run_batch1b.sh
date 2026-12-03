#!/usr/bin/env bash
# First batch, rerun from benchmark-freeze-v2 (locked harness, scoring-v2). Order fixed by the lead:
# main model E0 (3 runs) -> main model E1 (3 runs) -> leaderboard models E0 (1 run), then simulator control and E4.
#   CLB_COMMIT=<commit> bash scripts/run_batch1b.sh
# The gateway key is read once from /dev/shm/clb-b1b.k and the file is removed. Finished result files are reused.
cd "$(dirname "$0")/.."
PY=${PY:-~/miniconda3/envs/rift-gpu/bin/python}
if [ -f /dev/shm/clb-b1b.k ]; then
  export CASE_LIFECYCLE_API_KEY=$($PY -c "print(open('/dev/shm/clb-b1b.k', encoding='utf-8-sig').read().strip())")
  rm -f /dev/shm/clb-b1b.k
fi
[ -n "$CASE_LIFECYCLE_API_KEY" ] || { echo "no key"; exit 1; }
export CASE_LIFECYCLE_API_BASE=http://10.130.138.46:8010/v1 PYTHONUTF8=1
export no_proxy=10.130.138.46,127.0.0.1,localhost NO_PROXY=10.130.138.46,127.0.0.1,localhost
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
SIM=dashscope/qwen3.7-plus
TEST="300 301 302 303 304 305 306 307 308 309 390 391 392 393"
OUT=runs/batch1b
mkdir -p $OUT

batch() {  # stream run model group workers [extra args]
  local stream=$1 r=$2 model=$3 group=$4 workers=$5; shift 5
  echo "$(date '+%F %T') start $stream r$r $model $group" >> $OUT/streams.log
  $PY scripts/run_group_batch.py --output $OUT/$stream/r$r --model $model --groups $group --workers $workers "$@" \
    >> $OUT/$stream.out.txt 2>> $OUT/$stream.err.txt
  echo "$(date '+%F %T') end $stream r$r" >> $OUT/streams.log
}

# The key allows about 100 requests a minute across all models: about 14 runs in flight.
# 12/3: every first-batch stream runs once (decided after the leaderboard change; see the change log).
batch main-E0 1 dashscope/qwen3.7-plus E0 14 --user-model $SIM --seeds $TEST
batch main-E1 1 dashscope/qwen3.7-plus E1 14 --user-model $SIM --seeds $TEST
board() {  # model workers
  local slug=${1//\//-}; slug=${slug//./-}
  batch "E0-$slug" 1 $1 E0 $2 --user-model $SIM --seeds $TEST
}
board huawei/GLM-5.3 4 & board dashscope/kimi-k3 3 & board dashscope/qwen3.8-max 3 &
board dashscope/deepseek-v4.1-flash 2 & board dashscope/qwen3.6-35b-a3b 2 &
wait
batch simcontrol 1 dashscope/qwen3.7-plus E0 14 --user-model dashscope/kimi-k3 --seeds 300 301
batch main-E4 1 dashscope/qwen3.7-plus E0 10 --user-model $SIM --seeds 300 301 302 303 304 305 306 307 308 309 \
  --templates cancel-partial-success --wakes single
echo "$(date '+%F %T') batch 1b finished" >> $OUT/streams.log
