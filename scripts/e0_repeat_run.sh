# E0 repeated 3 times (lead's decision 12/9): same code and settings, to measure how much E0 moves between runs.
# Main model qwen3.7-plus, customer simulator qwen3.7-plus, dev seeds 400-404 (200 case-settings per repeat).
cd ~/projects/CaseLifecycleBench-6daa913
PY=~/miniconda3/envs/rift-gpu/bin/python
OUT=runs/e0-repeat
LOG=$OUT/streams.log
mkdir -p $OUT
if [ -f /dev/shm/clb-e0rep.k ]; then
  export CASE_LIFECYCLE_API_KEY=$($PY -c "print(open('/dev/shm/clb-e0rep.k', encoding='utf-8-sig').read().strip())")
  rm -f /dev/shm/clb-e0rep.k
fi
[ -n "$CASE_LIFECYCLE_API_KEY" ] || { echo "$(date '+%F %T') no key, stopping" >> $LOG; exit 1; }
export CLB_COMMIT=6daa913 CASE_LIFECYCLE_API_BASE=http://10.130.138.46:8010/v1 PYTHONUTF8=1
export no_proxy=10.130.138.46,127.0.0.1,localhost NO_PROXY=10.130.138.46,127.0.0.1,localhost
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
M=dashscope/qwen3.7-plus
SEEDS="400 401 402 403 404"

rep() {  # name
  echo "$(date '+%F %T') start $1" >> $LOG
  $PY scripts/run_group_batch.py --output $OUT/$1 --model $M --user-model $M --workers 8 --groups E0 --seeds $SEEDS \
    >> $OUT/$1.out.txt 2>> $OUT/$1.err.txt
  echo "$(date '+%F %T') end $1" >> $LOG
}
rep r1 &
rep r2 &
rep r3 &
wait
echo "$(date '+%F %T') e0-repeat finished" >> $LOG