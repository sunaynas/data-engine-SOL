"""S2(f): hand-scoring sheet. One self-contained HTML (frame strips inlined, so it opens anywhere) plus
review.csv with an empty verdict column. Verdicts typed into the HTML autosave in the browser and export as CSV.

  python probes/s2_review.py [--run-id s2-probe-v1]  ->  runs/<run_id>/review.html, review.csv
"""
import argparse
import base64
import csv
import html
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--run-id", default="s2-probe-v1")
ap.add_argument("--frames", type=int, default=6)
args = ap.parse_args()
run = ROOT / "runs" / args.run_id
clips = [json.loads(x) for x in (ROOT / "data/probe/clips.jsonl").read_text().splitlines()]
metrics = {json.loads(x)["unit_id"]: json.loads(x) for x in (run / "metrics.jsonl").read_text().splitlines()}


def strip(clip):
    """n evenly spaced frames, 120 px tall, as one JPEG, with the source frame number of each."""
    n, total = args.frames, clip["n_frames"]
    idx = [round(i * (total - 1) / (n - 1)) for i in range(n)]
    sel = "+".join(f"eq(n\\,{i})" for i in idx)
    jpg = subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-threads", "2", "-i", str(ROOT / clip["path"]),
                          "-vf", f"select='{sel}',scale=-2:120,tile={n}x1", "-frames:v", "1", "-q:v", "6",
                          "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True, check=True).stdout
    return base64.b64encode(jpg).decode(), [clip["start_frame"] + i for i in idx]


def esc(x):
    return html.escape("" if x is None else str(x))


def yn(v):
    return "–" if v is None else ("✓" if v else "✗")


rows_html, csv_rows = [], []
for c in clips:
    m = metrics.get(c["clip_id"], {})
    sp = run / "scripts" / f"{c['clip_id']}.json"
    script = json.loads(sp.read_text()) if sp.exists() else None
    b64, fidx = strip(c)
    steps = "".join(
        f"<tr><td>{s['t']['frame']}</td><td>{esc(s['verb']['value'])}</td><td><b>{s['verb']['canonical']}</b></td>"
        f"<td>{s['verb']['confidence']:.2f}</td><td>{esc(s['args']['object'])}</td><td>{esc(s['args']['target'])}</td></tr>"
        for s in (script or {}).get("steps", []))
    instr = esc(script["language"]["instruction"]) if script else f"<i>no script: {esc(m.get('error'))}</i>"
    scores = (f"seq {yn(m.get('verb_sequence_correct'))} · obj {yn(m.get('object_arg_correct'))} · "
              f"tgt {yn(m.get('target_arg_correct'))} · grasp err {esc(m.get('grasp_err_frames'))} f · "
              f"release err {esc(m.get('release_err_frames'))} f")
    rows_html.append(f"""
<section class="clip" data-id="{c['clip_id']}">
  <h2>{c['clip_id']} <small>{c['participant_id']} · frames {c['start_frame']}–{c['end_frame']} @ {c['fps']:.2f} fps</small></h2>
  <img class="strip" src="data:image/jpeg;base64,{b64}" alt="frames {fidx}">
  <div class="fidx">frames {', '.join(map(str, fidx))} · <a href="../../{c['path']}">clip mp4 (local)</a></div>
  <div class="grid">
    <div><h3>EPIC labels</h3>
      <p>take <b>“{esc(c['take_narration'])}”</b> frames {c['take_start_frame']}–{c['take_stop_frame']}</p>
      <p>put <b>“{esc(c['put_narration'])}”</b> frames {c['put_start_frame']}–{c['put_stop_frame']}</p>
      <p class="muted">put nouns: {esc(', '.join(c['put_all_nouns']))}</p></div>
    <div><h3>Predicted script</h3>
      <p class="instr">“{instr}”</p>
      <table><tr><th>frame</th><th>verb</th><th>canonical</th><th>conf</th><th>object</th><th>target</th></tr>{steps}</table></div>
  </div>
  <p class="scores">Auto: {scores}</p>
  <label>Your verdict
    <select class="verdict"><option value=""></option><option>correct</option><option>partly</option><option>wrong</option></select></label>
  <input class="note" placeholder="note (optional)">
</section>""")
    csv_rows.append({"clip_id": c["clip_id"], "take_narration": c["take_narration"], "put_narration": c["put_narration"],
                     "pred_instruction": script["language"]["instruction"] if script else "",
                     "pred_steps": " | ".join(f"{s['verb']['canonical']}({s['args']['object'] or ''}"
                                              f"->{s['args']['target'] or ''})@{s['t']['frame']}"
                                              for s in (script or {}).get("steps", [])),
                     "auto_seq": m.get("verb_sequence_correct"), "auto_obj": m.get("object_arg_correct"),
                     "auto_tgt": m.get("target_arg_correct"), "grasp_err_frames": m.get("grasp_err_frames"),
                     "release_err_frames": m.get("release_err_frames"), "verdict": "", "note": ""})

page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>S2 Review Sheet</title>
<style>
:root{{--bg:#fafaf8;--fg:#1d1d1b;--muted:#6b6b66;--card:#fff;--line:#e3e3de;--accent:#2f5d8a}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{--bg:#161615;--fg:#ecece8;--muted:#9d9d97;--card:#20201e;--line:#34342f;--accent:#8db4dc}}}}
:root[data-theme="dark"]{{--bg:#161615;--fg:#ecece8;--muted:#9d9d97;--card:#20201e;--line:#34342f;--accent:#8db4dc}}
body{{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:16px}}
header{{position:sticky;top:0;background:var(--bg);padding:8px 0;border-bottom:1px solid var(--line);z-index:1}}
.clip{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:16px 0}}
h2{{font-size:16px;margin:0 0 8px}} h2 small{{color:var(--muted);font-weight:400}} h3{{font-size:13px;margin:4px 0;color:var(--muted)}}
.strip{{max-width:100%;border-radius:4px;display:block}} .fidx,.muted{{color:var(--muted);font-size:12px}}
.grid{{display:grid;grid-template-columns:1fr 1.4fr;gap:16px}} @media(max-width:700px){{.grid{{grid-template-columns:1fr}}}}
table{{border-collapse:collapse;font-size:12px;width:100%}} td,th{{border-bottom:1px solid var(--line);padding:2px 6px;text-align:left}}
.instr{{font-style:italic}} .scores{{font-size:12px}} a{{color:var(--accent)}}
select,input,button{{font:inherit;padding:4px 6px}} .note{{width:min(420px,100%)}}
</style></head><body>
<header><b>S2 extraction review</b> — {len(clips)} clips, run <code>{args.run_id}</code>.
Verdicts autosave in this browser. <button id="dl">Export verdicts CSV</button> <span id="done"></span></header>
{''.join(rows_html)}
<script>
const K='s2-review-{args.run_id}';let st={{}};try{{st=JSON.parse(localStorage.getItem(K)||'{{}}')}}catch(e){{}}
const secs=[...document.querySelectorAll('.clip')];
function count(){{document.getElementById('done').textContent=secs.filter(s=>s.querySelector('.verdict').value).length+' / '+secs.length+' scored'}}
secs.forEach(s=>{{const id=s.dataset.id,v=s.querySelector('.verdict'),n=s.querySelector('.note');
 if(st[id]){{v.value=st[id].v||'';n.value=st[id].n||''}}
 const save=()=>{{st[id]={{v:v.value,n:n.value}};try{{localStorage.setItem(K,JSON.stringify(st))}}catch(e){{}};count()}};
 v.onchange=save;n.oninput=save}});count();
document.getElementById('dl').onclick=()=>{{const q=x=>'"'+String(x).replace(/"/g,'""')+'"';
 const rows=[['clip_id','verdict','note'],...secs.map(s=>[s.dataset.id,s.querySelector('.verdict').value,s.querySelector('.note').value])];
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([rows.map(r=>r.map(q).join(',')).join('\\n')],{{type:'text/csv'}}));
 a.download='s2_verdicts.csv';a.click()}};
</script></body></html>"""
(run / "review.html").write_text(page)
with open(run / "review.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(csv_rows[0]))
    w.writeheader()
    w.writerows(csv_rows)
print(f"wrote {run / 'review.html'} ({(run / 'review.html').stat().st_size / 1e6:.1f} MB) and review.csv")
