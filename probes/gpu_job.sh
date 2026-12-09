#!/usr/bin/env bash
# Run one GPU job: wait while other users are on the GPU (gpu_wait.sh), take our GPU lock, sample whole-card memory
# once a second while holding it, and append "name rc seconds peak_MiB start_MiB" to <logdir>/gpu_jobs.tsv.
# Usage: gpu_job.sh <name> <logdir> <cmd...>   (stdout/stderr of cmd go to <logdir>/<name>.log)
set -u
NAME=$1; LOG=$(realpath -m "$2"); shift 2
P=$(dirname "$(realpath "$0")")
mkdir -p "$LOG"
"$P/gpu_wait.sh" "$LOG/gpu_waits.log"
exec 9>~/vla-recon/.gpu_big.lock; flock 9
"$P/gpu_wait.sh" "$LOG/gpu_waits.log"  # re-check after the lock: waiting for it can take an hour
base=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 1000 > "$LOG/vram_$NAME.csv" 9>&- & SMI=$!
t0=$(date +%s)
nice -n 10 "$@" > "$LOG/$NAME.log" 2>&1 9>&-
rc=$?
kill $SMI; wait $SMI 2>/dev/null
printf "%s\trc=%s\t%ss\tpeak_mib=%s\tstart_mib=%s\n" "$NAME" $rc $(( $(date +%s) - t0 )) "$(sort -n "$LOG/vram_$NAME.csv" | tail -1)" "$base" >> "$LOG/gpu_jobs.tsv"
exit $rc
