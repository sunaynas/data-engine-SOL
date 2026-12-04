#!/usr/bin/env bash
# Shared GPU etiquette: block until no other user's process is on the GPU, then return.
# Checks every POLL_S seconds; logs each wait to stderr (and to $1 if given).
# Our own processes don't count: the GPU lock (~/vla-recon/.gpu_big.lock) already serialises them.
POLL_S=${POLL_S:-60}
LOG=${1:-/dev/null}
waited=0
while :; do
  others=""
  for pid in $(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits); do
    u=$(ps -o user= -p "$pid" 2>/dev/null | tr -d ' ')
    # a PID ps cannot see (another container/namespace) counts as another user
    if [[ -z $u || $u != "$USER" ]]; then others+="$pid(${u:-unknown}) "; fi
  done
  if [[ -z $others ]]; then
    (( waited > 0 )) && echo "$(date '+%F %T') gpu free after ${waited}s" | tee -a "$LOG" >&2
    exit 0
  fi
  echo "$(date '+%F %T') waiting: other users on the GPU: $others" | tee -a "$LOG" >&2
  sleep "$POLL_S"; waited=$((waited + POLL_S))
done
