# Data behind the Nov 23 report

`runs/` is gitignored, so this folder keeps a copy of the small result files that `../report.md` cites:
- settle, swap, IoU, environment-fit and cause labels (JSON)
- DROID calibration, stereo and replay results (JSON, plus each replay's real-vs-sim MP4)
- SimFoundry stage timings and Gemini spend ledgers (`stages.tsv`, `gemini_ledger.jsonl`)

Paths mirror the repo's gitignored `runs/` folder: `data/runs/<run>/...` is a copy of `runs/<run>/...` as of Sunday night, Nov 22, 2026.
Not copied: meshes, trajectories (`*.npz`), response caches, stage logs, and the SimFoundry scene folders (they stay on the lab machine).
