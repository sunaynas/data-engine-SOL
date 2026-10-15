"""S2(f), published version: the hand-scoring sheet as a claude.ai Artifact page.

Verdicts go to the artifact's `db` capability (collection `verdicts`, one doc per clip id: {verdict, note,
updated_at}), so Claude can read them back with ArtifactData. Where db is unavailable the page falls back
to this browser's localStorage and says so.

  python probes/s2_review_artifact.py [--run-id s2-probe-v1]  ->  runs/<run_id>/review_artifact.html
"""
import argparse
import base64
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
summary = json.loads((run / "summary.json").read_text())


def strip(clip):
    n, total = args.frames, clip["n_frames"]
    idx = [round(i * (total - 1) / (n - 1)) for i in range(n)]
    sel = "+".join(f"eq(n\\,{i})" for i in idx)
    jpg = subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-threads", "2", "-i", str(ROOT / clip["path"]),
                          "-vf", f"select='{sel}',scale=-2:120,tile={n}x1", "-frames:v", "1", "-q:v", "6",
                          "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True, check=True).stdout
    return base64.b64encode(jpg).decode(), [clip["start_frame"] + i for i in idx]


rows = []
for c in clips:
    m = metrics[c["clip_id"]]
    sp = run / "scripts" / f"{c['clip_id']}.json"
    s = json.loads(sp.read_text()) if sp.exists() else None
    b64, fidx = strip(c)
    rows.append({
        "id": c["clip_id"], "participant": c["participant_id"], "fps": round(c["fps"], 2),
        "start": c["start_frame"], "end": c["end_frame"], "strip": b64, "fidx": fidx,
        "take": c["take_narration"], "take_f": [c["take_start_frame"], c["take_stop_frame"]],
        "put": c["put_narration"], "put_f": [c["put_start_frame"], c["put_stop_frame"]],
        "instr": s["language"]["instruction"] if s else None,
        "steps": [{"f": x["t"]["frame"], "v": x["verb"]["value"], "c": x["verb"]["canonical"],
                   "p": x["verb"]["confidence"], "o": x["args"]["object"] or "", "t": x["args"]["target"] or ""}
                  for x in (s or {}).get("steps", [])],
        "seq": m["verb_sequence_correct"], "obj": m["object_arg_correct"], "tgt": m["target_arg_correct"],
        "pobj": m["pred_object"], "gerr": m["grasp_err_frames"], "rerr": m["release_err_frames"],
    })

meta = {"run": args.run_id, "model": summary["model_id"], "n": len(rows), "usd": summary["usd_total"],
        "seq": summary["verb_sequence_correct"], "obj": summary["object_arg_accuracy"],
        "tgt": summary["target_arg_accuracy"]}

PAGE = r"""<title>S2 Clip Review</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
/* Layout: a sticky scoring bar over a single column of clip cards, like a lab notebook of annotated film strips. */
:root{
  --bg:#f4f5f3; --surface:#ffffff; --ink:#1b1f1e; --muted:#5d6663; --line:#dfe3e0;
  --accent:#1f5f73; --accent-soft:#e3eef1;
  --ok:#2c7a4b; --ok-soft:#e2f2e8; --mid:#99620a; --mid-soft:#f8ecd4; --bad:#b23b2b; --bad-soft:#f8e3df;
  --sans:"IBM Plex Sans",ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,SFMono-Regular,Menlo,monospace;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --bg:#121514; --surface:#1b1f1e; --ink:#e7ebe9; --muted:#9aa5a1; --line:#2d3432;
  --accent:#7cc0d4; --accent-soft:#1d3238;
  --ok:#78c896; --ok-soft:#1b3326; --mid:#e4b45c; --mid-soft:#3a2e15; --bad:#ef8e7f; --bad-soft:#3d221d; color-scheme:dark}}
:root[data-theme="dark"]{
  --bg:#121514; --surface:#1b1f1e; --ink:#e7ebe9; --muted:#9aa5a1; --line:#2d3432;
  --accent:#7cc0d4; --accent-soft:#1d3238;
  --ok:#78c896; --ok-soft:#1b3326; --mid:#e4b45c; --mid-soft:#3a2e15; --bad:#ef8e7f; --bad-soft:#3d221d; color-scheme:dark}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--ink);font:15px/1.5 var(--sans);margin:0}
.wrap{max-width:1040px;margin:0 auto;padding-inline:16px;padding-block:0 48px}
header.bar{position:sticky;top:env(safe-area-inset-top,0px);z-index:2;background:var(--bg);border-bottom:1px solid var(--line);padding-block:12px}
.bar-in{max-width:1040px;margin:0 auto;padding-inline:16px;display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center}
h1{font-size:18px;font-weight:600;margin:0;text-wrap:balance}
.meta{color:var(--muted);font-size:13px}
.prog{display:flex;align-items:center;gap:10px;flex:1 1 220px;min-width:0}
.track{flex:1;height:6px;border-radius:3px;background:var(--line);overflow:hidden}
.fill{height:100%;background:var(--accent);width:0;transition:width .25s}
.count{font:500 13px var(--mono);font-variant-numeric:tabular-nums;white-space:nowrap}
.filters{display:flex;gap:6px;flex-wrap:wrap}
.filters button,.seg button{font:500 13px var(--sans);border:1px solid var(--line);background:var(--surface);color:var(--ink);border-radius:6px;padding:5px 10px;cursor:pointer}
.filters button[aria-pressed="true"]{background:var(--accent-soft);border-color:var(--accent);color:var(--accent)}
button:focus-visible,input:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.status{font-size:12px;color:var(--muted);width:100%}
.intro{color:var(--muted);font-size:14px;max-width:70ch;margin:18px 0 6px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:16px;margin-top:16px;display:grid;gap:12px}
.card.scored{border-color:color-mix(in srgb,var(--accent) 35%,var(--line))}
.head{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:baseline}
.cid{font:600 15px var(--mono)}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-left:auto}
.chip{font:500 12px var(--mono);padding:2px 8px;border-radius:999px;background:var(--line);color:var(--muted)}
.chip.y{background:var(--ok-soft);color:var(--ok)} .chip.n{background:var(--bad-soft);color:var(--bad)}
.film{overflow-x:auto;border-radius:6px;background:#000}
.film img{display:block;height:120px;max-width:none}
.fidx{font:12px var(--mono);color:var(--muted);font-variant-numeric:tabular-nums}
.cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.5fr);gap:16px}
@media (max-width:720px){.cols{grid-template-columns:minmax(0,1fr)}}
.lbl{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 4px}
.nar{margin:0 0 6px} .nar b{font-weight:500} .fr{font:12px var(--mono);color:var(--muted)}
.instr{font-style:italic;margin:0 0 6px}
.tbl{overflow-x:auto} table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:4px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
th{font-weight:500;color:var(--muted)} td.n{font-family:var(--mono);font-variant-numeric:tabular-nums}
.cv{font:500 12px var(--mono)} .cv.unsupported{color:var(--bad)}
.score{display:flex;flex-wrap:wrap;gap:10px;align-items:center;border-top:1px solid var(--line);padding-top:12px}
.seg{display:inline-flex;gap:6px}
.seg button[data-v="correct"][aria-pressed="true"]{background:var(--ok-soft);border-color:var(--ok);color:var(--ok)}
.seg button[data-v="partly"][aria-pressed="true"]{background:var(--mid-soft);border-color:var(--mid);color:var(--mid)}
.seg button[data-v="wrong"][aria-pressed="true"]{background:var(--bad-soft);border-color:var(--bad);color:var(--bad)}
.note{flex:1 1 240px;min-width:0;font:14px var(--sans);padding:6px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink)}
.saved{font-size:12px;color:var(--muted);min-width:60px}
.empty{color:var(--muted);padding:24px 0}
@media (prefers-reduced-motion:reduce){.fill{transition:none}}
</style>

<header class="bar"><div class="bar-in">
  <h1>S2 clip review</h1>
  <div class="prog"><div class="track"><div class="fill" id="fill"></div></div><span class="count" id="count">0 / 0 scored</span></div>
  <div class="filters" role="group" aria-label="Show">
    <button type="button" id="f-all" data-f="all" aria-pressed="true">All</button>
    <button type="button" id="f-todo" data-f="todo" aria-pressed="false">Unscored</button>
    <button type="button" id="f-flag" data-f="flag" aria-pressed="false">Auto-flagged</button>
  </div>
  <div class="status" id="status">Connecting to saved verdicts…</div>
</div></header>

<main class="wrap">
  <p class="intro" id="intro"></p>
  <div id="list"></div>
</main>

<script id="data" type="application/json">__DATA__</script>
<script>
(function(){
const D = JSON.parse(document.getElementById('data').textContent);
const META = D.meta, ROWS = D.rows;
const LS = 's2-review-' + META.run;
let verdicts = {};          // id -> {verdict, note}
let db = null, filter = 'all';
const $ = s => document.querySelector(s);

$('#intro').textContent = `${META.n} take→put clips from EPIC-KITCHENS, each run through ${META.model}. ` +
  `Auto-scores: step order ${META.seq[0]}/${META.seq[1]}, object ${META.obj[0]}/${META.obj[1]}, ` +
  `destination ${META.tgt[0]}/${META.tgt[1]}. Mark each clip correct, partly or wrong against what you see in the frames.`;

function el(tag, attrs, ...kids){
  const e = document.createElement(tag);
  for (const [k,v] of Object.entries(attrs||{})) {
    if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v; else e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}
function chip(label, v){ return el('span',{class:'chip ' + (v===true?'y':v===false?'n':''), text: label + (v===true?' ✓':v===false?' ✗':' –')}); }
function flagged(r){ return r.seq===false || r.obj===false || r.tgt===false; }

function card(r){
  const steps = el('table',{}, el('tr',{}, ...['frame','verb','canonical','conf','object','target'].map(h=>el('th',{text:h}))));
  for (const s of r.steps) steps.append(el('tr',{},
    el('td',{class:'n',text:String(s.f)}), el('td',{text:s.v}), el('td',{}, el('span',{class:'cv '+s.c,text:s.c})),
    el('td',{class:'n',text:s.p.toFixed(2)}), el('td',{text:s.o}), el('td',{text:s.t})));
  const seg = el('div',{class:'seg',role:'group','aria-label':'Verdict for '+r.id});
  for (const v of ['correct','partly','wrong']) {
    const b = el('button',{type:'button','data-v':v,id:`v-${r.id}-${v}`,'aria-pressed':'false',text:v});
    b.addEventListener('click', () => save(r.id, {verdict: (verdicts[r.id]||{}).verdict===v ? '' : v}));
    seg.append(b);
  }
  const note = el('input',{class:'note',id:'n-'+r.id,placeholder:'What was wrong? (optional)','aria-label':'Note for '+r.id});
  note.addEventListener('change', () => save(r.id, {note: note.value.trim()}));
  const c = el('section',{class:'card',id:'c-'+r.id},
    el('div',{class:'head'}, el('span',{class:'cid',text:r.id}),
      el('span',{class:'meta',text:`${r.participant} · frames ${r.start}–${r.end} · ${r.fps} fps`}),
      el('div',{class:'chips'}, chip('order', r.seq), chip('object', r.obj), chip('target', r.tgt))),
    el('div',{class:'film'}, el('img',{src:'data:image/jpeg;base64,'+r.strip, alt:`Six frames from ${r.id}`, loading:'lazy'})),
    el('div',{class:'fidx',text:'frames ' + r.fidx.join(' · ')}),
    el('div',{class:'cols'},
      el('div',{}, el('p',{class:'lbl',text:'EPIC annotators wrote'}),
        el('p',{class:'nar'}, el('b',{text:'“'+r.take+'”'}), ' ', el('span',{class:'fr',text:`${r.take_f[0]}–${r.take_f[1]}`})),
        el('p',{class:'nar'}, el('b',{text:'“'+r.put+'”'}), ' ', el('span',{class:'fr',text:`${r.put_f[0]}–${r.put_f[1]}`})),
        el('p',{class:'fr',text:`grasp off by ${r.gerr ?? '–'} f · release off by ${r.rerr ?? '–'} f`})),
      el('div',{}, el('p',{class:'lbl',text:'Gemini wrote'}),
        el('p',{class:'instr',text: r.instr ? '“'+r.instr+'”' : 'No script'}),
        el('div',{class:'tbl'}, steps))),
    el('div',{class:'score'}, seg, note, el('span',{class:'saved',id:'s-'+r.id})));
  return c;
}

const list = $('#list');
for (const r of ROWS) list.append(card(r));

function paint(){
  let done = 0;
  for (const r of ROWS) {
    const v = verdicts[r.id] || {};
    if (v.verdict) done++;
    for (const b of document.querySelectorAll(`#c-${CSS.escape(r.id)} .seg button`)) b.setAttribute('aria-pressed', String(b.dataset.v === v.verdict));
    const n = document.getElementById('n-'+r.id);
    if (n && document.activeElement !== n) n.value = v.note || '';
    const c = document.getElementById('c-'+r.id);
    c.classList.toggle('scored', !!v.verdict);
    c.hidden = (filter==='todo' && !!v.verdict) || (filter==='flag' && !flagged(r));
  }
  $('#count').textContent = `${done} / ${ROWS.length} scored`;
  $('#fill').style.width = (100*done/ROWS.length) + '%';
}
for (const b of document.querySelectorAll('.filters button')) b.addEventListener('click', () => {
  filter = b.dataset.f;
  for (const x of document.querySelectorAll('.filters button')) x.setAttribute('aria-pressed', String(x===b));
  paint();
});

function lsLoad(){ try { return JSON.parse(localStorage.getItem(LS) || '{}'); } catch(e){ return {}; } }
function lsSave(){ try { localStorage.setItem(LS, JSON.stringify(verdicts)); } catch(e){} }

const pending = {};   // one write at a time per clip
async function save(id, patch){
  const next = Object.assign({verdict:'', note:''}, verdicts[id], patch);
  verdicts[id] = next; paint();
  const s = document.getElementById('s-'+id);
  if (!db) { lsSave(); s.textContent = 'Saved here'; return; }
  s.textContent = 'Saving…';
  const prev = pending[id] || Promise.resolve();
  pending[id] = prev.then(() => db.collection('verdicts').doc(id).set({verdict: next.verdict, note: next.note, updated_at: new Date().toISOString()}))
    .then(() => { s.textContent = 'Saved'; })
    .catch(e => { s.textContent = e && e.code === 'invalid_argument' ? 'Read-only' : 'Not saved'; });
}

paint();
(async () => {
  try { db = window.claude ? await window.claude.use('db') : null; } catch(e) { db = null; }
  if (!db) {
    verdicts = lsLoad(); paint();
    $('#status').textContent = 'Verdicts are saved in this browser only.';
    return;
  }
  $('#status').textContent = 'Verdicts save automatically.';
  db.collection('verdicts').onSnapshot(snap => {
    for (const d of snap.docs) { const x = d.data(); verdicts[d.id] = {verdict: x.verdict || '', note: x.note || ''}; }
    paint();
  }, () => { $('#status').textContent = 'Lost the connection to saved verdicts. Reload the page to reconnect.'; });
})();
})();
</script>
"""

out = run / "review_artifact.html"
out.write_text(PAGE.replace("__DATA__", json.dumps({"meta": meta, "rows": rows}).replace("</", "<\\/")))
print(f"wrote {out} ({out.stat().st_size / 1e6:.2f} MB)")
