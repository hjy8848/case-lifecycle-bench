# Batch 1b repair: the qwen3.6 leaderboard stream stopped at 381/472 when the old launcher was stopped on 12-04.
# run_one keeps finished results, so this runs only the missing jobs, with the same settings as run_batch1b.sh.
cd ~/projects/CaseLifecycleBench-271e144
PY=~/miniconda3/envs/rift-gpu/bin/python
OUT=runs/batch1b
LOG=$OUT/streams.log
if [ -f /dev/shm/clb-b1d.k ]; then
  export CASE_LIFECYCLE_API_KEY=$($PY -c "print(open('/dev/shm/clb-b1d.k', encoding='utf-8-sig').read().strip())")
  rm -f /dev/shm/clb-b1d.k
fi
[ -n "$CASE_LIFECYCLE_API_KEY" ] || { echo "$(date '+%F %T') b1d: no key, stopping" >> $LOG; exit 1; }
export CLB_COMMIT=271e144 CASE_LIFECYCLE_API_BASE=http://10.130.138.46:8010/v1 PYTHONUTF8=1
export no_proxy=10.130.138.46,127.0.0.1,localhost NO_PROXY=10.130.138.46,127.0.0.1,localhost
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
S=E0-dashscope-qwen3-6-35b-a3b
echo "$(date '+%F %T') start $S r1 dashscope/qwen3.6-35b-a3b E0 (resume)" >> $LOG
$PY scripts/run_group_batch.py --output $OUT/$S/r1 --model dashscope/qwen3.6-35b-a3b --groups E0 --workers 8 \
  --user-model dashscope/qwen3.7-plus --seeds 300 301 302 303 304 305 306 307 308 309 390 391 392 393 \
  >> $OUT/$S.out.txt 2>> $OUT/$S.err.txt
echo "$(date '+%F %T') end $S r1" >> $LOG

