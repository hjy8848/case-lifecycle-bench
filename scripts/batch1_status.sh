#!/usr/bin/env bash
# Progress of the first batch: finished runs per stream, retries (infrastructure vs error), stream log tail.
cd "$(dirname "$0")/../runs/batch1" || exit 1
date '+%F %T (server clock)'
for s in */; do
  s=${s%/}
  n=$(find "$s" -name '*--*--*--*.json' | wc -l)
  case $s in main-E4) total=30;; simcontrol) total=80;; *) total=1416;; esac
  infra=$(cat "$s"/r*/progress.log 2>/dev/null | grep -c 'retry .*infrastructure')
  err=$(cat "$s"/r*/progress.log 2>/dev/null | grep -c 'retry .*: error')
  printf '%-36s %5d/%-5d retries: infra %-4d error %d\n' "$s" "$n" "$total" "$infra" "$err"
done
echo; tail -n 3 streams.log
for f in *.err.txt; do [ -s "$f" ] && { echo "== $f"; tail -n 3 "$f"; }; done
