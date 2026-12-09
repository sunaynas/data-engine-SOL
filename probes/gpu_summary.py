"""Sum GPU wall time and whole-card peak memory per item from every gpu_jobs.tsv / stages.tsv under runs/
written since a start time. Peaks are whole-card nvidia-smi samples (include other users if any were on)."""
import re, sys, os, time, glob, collections, datetime
since = datetime.datetime.fromisoformat(sys.argv[1] if len(sys.argv) > 1 else "2026-12-08 22:00").timestamp()
item = lambda f: ("A5 recon" if f.startswith("runs/a5-recon") else "A5 chain" if f.startswith("runs/a5/")
                  else f.split("/")[1].split("-")[0].upper())
agg = collections.defaultdict(lambda: [0, 0, 0])
for f in sorted(glob.glob("runs/**/gpu_jobs.tsv", recursive=True) + glob.glob("runs/**/stages.tsv", recursive=True)):
    if os.path.getmtime(f) < since: continue
    for ln in open(f):
        t = re.search(r"(?:time=|secs=|\t)(\d+)s?(?:\s|$)", ln); p = re.search(r"(?:gpu_mib_peak|peak_mib|peak_MiB)=(\d+)", ln, re.I)
        if not (t and p): continue
        a = agg[item(f)]; a[0] += 1; a[1] += int(t.group(1)); a[2] = max(a[2], int(p.group(1)))
print("| item | GPU jobs | GPU time | whole-card peak |\n|---|---|---|---|")
tot = 0
for k, (n, s, p) in sorted(agg.items()):
    tot += s; print(f"| {k} | {n} | {s/60:.0f} min | {p:,} MiB |")
print(f"| **total** | | **{tot/3600:.1f} h** | |")
