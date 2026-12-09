#!/usr/bin/env bash
# Take our GPU lock, then (re-)check that no other user is on the GPU, then run the command holding the lock.
# Appends "<cmd basename> rc seconds peak_MiB start_MiB" (whole card) to gpu_jobs.tsv next to <wait_log>.
# Usage: gpu_locked.sh <wait_log> <cmd...>
LOG=$1; shift
exec 9>~/vla-recon/.gpu_big.lock; flock 9
"$(dirname "$(realpath "$0")")/gpu_wait.sh" "$LOG"
V=$(mktemp); base=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 1000 > "$V" 9>&- & SMI=$!
t0=$(date +%s)
"$@" 9>&-
rc=$?
kill $SMI; wait $SMI 2>/dev/null
name=$(for x in "$@"; do case $x in *.py) basename "$x" .py; break;; esac; done)
printf "%s\trc=%s\t%ss\tpeak_mib=%s\tstart_mib=%s\n" "${name:-$1}" $rc $(( $(date +%s) - t0 )) "$(sort -n "$V" | tail -1)" "$base" >> "$(dirname "$LOG")/gpu_jobs.tsv"
rm -f "$V"
exit $rc
