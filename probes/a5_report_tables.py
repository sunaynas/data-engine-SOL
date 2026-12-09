"""Rewrite the two A5 tables in results/2026-12-11/report.md (between <!-- a5:rule --> / <!-- a5:eye --> markers and
<!-- /a5 -->) from runs/a5/table.json and runs/a5-eye/table.json (probes/a5_table.py output)."""
import json, re, sys
from pathlib import Path
CONDS = ["c1_mono", "c2_mono_robotref", "c3_stereo", "c4_stereo_robotref", "c5_demo"]
HEAD = ("| episode | c1 mono s = 1 | c2 mono, robot-ref | c3 stereo + snap | c4 stereo + snap, robot-ref | c5 demo-calibrated |\n"
        "|---|---|---|---|---|---|\n")

def cell(x):
    if x["mode"] == "success":
        return "**S**"
    if x["mode"] == "not run":
        return f"not run ({x['why']})"
    return f"{x['mode']} ({x['grasp_dist_cm']} cm)"

def table(j, eye=None):
    out = HEAD
    for sc, v in j["episodes"].items():
        name = sc.replace("a5_", "").replace("_", " ", 1)
        if eye and sc in eye and eye[sc].get("X"):
            name += f" ({eye[sc]['X']} / {eye[sc]['Y']})"
        cs = []
        for c in CONDS:
            a, b = cell(v["cells"][f"{c}-none"]), cell(v["cells"][f"{c}-weld"])
            cs.append(a if a == b else f"{a} / {b}")
        out += f"| {name} | " + " | ".join(cs) + " |\n"
    t = j["totals"]
    out += "| **success, plain / assist** | " + " | ".join(
        f"{t[c + '-none'][0]} of {t[c + '-none'][1]} / {t[c + '-weld'][0]} of {t[c + '-weld'][1]}" for c in CONDS) + " |\n"
    return out

p = Path("results/2026-12-11/report.md"); s = p.read_text()
eye = json.loads(Path("runs/a5-select/eye_map.json").read_text())
for tag, f, e in (("rule", "runs/a5/table.json", None), ("eye", "runs/a5-eye/table.json", eye)):
    new = f"<!-- a5:{tag} -->\n" + table(json.loads(Path(f).read_text()), e) + "<!-- /a5 -->"
    s, n = re.subn(rf"<!-- a5:{tag} -->.*?<!-- /a5 -->", lambda m: new, s, flags=re.S)
    assert n == 1, tag
p.write_text(s)
print("ok")
