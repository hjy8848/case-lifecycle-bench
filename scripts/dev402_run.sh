# Dev check decided 12/8 (lead): seeds 402-404 (not used for tuning), Poll and Push, E0 and E3S (v2.2.1),
# main model qwen3.7-plus and GLM-5.3. The customer simulator stays qwen3.7-plus for every stream.
cd ~/projects/CaseLifecycleBench-__HASH__
PY=~/miniconda3/envs/rift-gpu/bin/python
OUT=runs/dev-402
LOG=$OUT/streams.log
mkdir -p $OUT
if [ -f /dev/shm/clb-dev402.k ]; then
  export CASE_LIFECYCLE_API_KEY=$($PY -c "print(open('/dev/shm/clb-dev402.k', encoding='utf-8-sig').read().strip())")
  rm -f /dev/shm/clb-dev402.k
fi
[ -n "$CASE_LIFECYCLE_API_KEY" ] || { echo "$(date '+%F %T') no key, stopping" >> $LOG; exit 1; }
export CLB_COMMIT=__HASH__ CASE_LIFECYCLE_API_BASE=http://10.130.138.46:8010/v1 PYTHONUTF8=1
export no_proxy=10.130.138.46,127.0.0.1,localhost NO_PROXY=10.130.138.46,127.0.0.1,localhost
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
SIM=dashscope/qwen3.7-plus
SEEDS="402 403 404"

batch() {  # stream model workers [args]
  local stream=$1 model=$2 workers=$3; shift 3
  echo "$(date '+%F %T') start $stream" >> $LOG
  $PY scripts/run_group_batch.py --output $OUT/$stream --model $model --user-model $SIM --workers $workers "$@" \
    >> $OUT/$stream.out.txt 2>> $OUT/$stream.err.txt
  echo "$(date '+%F %T') end $stream" >> $LOG
}
batch qwen-E3S dashscope/qwen3.7-plus 8 --groups E3S --seeds $SEEDS &
batch qwen-E0 dashscope/qwen3.7-plus 6 --groups E0 --seeds $SEEDS &
batch glm-E3S huawei/GLM-5.3 6 --groups E3S --seeds $SEEDS &
batch glm-E0 huawei/GLM-5.3 4 --groups E0 --seeds $SEEDS &
wait
echo "$(date '+%F %T') dev-402 finished" >> $LOG
