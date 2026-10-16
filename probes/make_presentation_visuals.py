"""Slide-ready PNGs (16:9, 2400x1350) for the S1/S2 update, built from the real run outputs.

  python probes/make_presentation_visuals.py  ->  docs/presentation/*.png (+ demo_reach.mp4)
"""
import io
import json
import shutil
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402
from PIL import Image  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/presentation"
OUT.mkdir(parents=True, exist_ok=True)
RUN = ROOT / "runs/s2-probe-v1"

INK, MUTED, GRID = "#1b1f1e", "#5d6663", "#dfe3e0"
ACCENT, ACCENT_LIGHT, PALE = "#1f5f73", "#a9cbd5", "#eef4f5"
OK, BAD = "#2c7a4b", "#b23b2b"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15, "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": INK, "axes.edgecolor": GRID, "figure.facecolor": "white"})
W, H, DPI = 12, 6.75, 200

clips = {json.loads(x)["clip_id"]: json.loads(x) for x in (ROOT / "data/probe/clips.jsonl").read_text().splitlines()}
summary = json.loads((RUN / "summary.json").read_text())
ground = json.loads((ROOT / "data/probe/groundable_nouns.json").read_text())


def frame(path, n):
    png = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-i", str(path), "-vf", f"select=eq(n\\,{n})",
                          "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return Image.open(io.BytesIO(png)).convert("RGB")


def title(fig, t, sub=None):
    fig.text(0.04, 0.93, t, fontsize=26, weight="bold", va="top")
    if sub:
        fig.text(0.04, 0.855, sub, fontsize=15, color=MUTED, va="top")


def save(fig, name):
    fig.savefig(OUT / name, dpi=DPI)
    plt.close(fig)
    print("wrote", name)


# 1. pipeline -------------------------------------------------------------------------------------------------
fig = plt.figure(figsize=(W, H))
title(fig, "From kitchen video to robot training data", "This week: the two riskiest stages, tested before building the rest")
ax = fig.add_axes([0, 0, 1, 0.8]); ax.set_xlim(0, 100); ax.set_ylim(0, 60); ax.axis("off")
stages = [("Kitchen video", "EPIC-KITCHENS clip", "done"), ("Read the action", "Gemini writes a\ngoal script", "done"),
          ("Match objects", "noun → sim object", "done"), ("Robot replays it", "Panda in RoboCasa", "next"),
          ("Training data", "successful episodes", "later"), ("Train a policy", "SmolVLA vs. teleop", "later")]
xs = [3, 19.5, 36, 52.5, 69, 85.5]
for (h, s, st), x in zip(stages, xs):
    fc, ec, tc = {"done": (ACCENT, ACCENT, "white"), "next": (PALE, ACCENT, INK), "later": ("white", GRID, MUTED)}[st]
    ax.add_patch(FancyBboxPatch((x, 26), 13, 16, boxstyle="round,pad=0.4,rounding_size=1.2", fc=fc, ec=ec, lw=2))
    ax.text(x + 6.5, 36.5, h, ha="center", va="center", fontsize=12.5, weight="bold", color=tc)
    ax.text(x + 6.5, 30.5, s, ha="center", va="center", fontsize=11.5, color=tc if st == "done" else MUTED)
for x in xs[:-1]:
    ax.annotate("", xy=(x + 16.2, 34), xytext=(x + 13.6, 34), arrowprops=dict(arrowstyle="-|>", color=MUTED, lw=1.5))
ax.add_patch(plt.Rectangle((3, 13.6), 2, 3, fc=ACCENT, ec=ACCENT)); ax.text(6, 15, "measured this week (S2)", va="center", color=INK)
ax.add_patch(plt.Rectangle((36, 13.6), 2, 3, fc=PALE, ec=ACCENT, lw=1.5)); ax.text(39, 15, "next session (S3)", va="center")
ax.add_patch(plt.Rectangle((62, 13.6), 2, 3, fc="white", ec=GRID, lw=1.5)); ax.text(65, 15, "later sessions", va="center", color=MUTED)
ax.text(3, 6, "The simulator (RoboCasa kitchen + Franka Panda) is installed and rendering on the lab GPU (S1).",
        color=MUTED, fontsize=13)
save(fig, "01_pipeline.png")

# 2. worked example -------------------------------------------------------------------------------------------
cid = "P01_108_9"; c = clips[cid]
script = json.loads((RUN / "scripts" / f"{cid}.json").read_text())
fig = plt.figure(figsize=(W, H))
title(fig, "One real clip: what Gemini wrote", f"EPIC-KITCHENS {cid} · Gemini never sees the human labels")
picks = [(0, "start"), (1126 - c["start_frame"], "grasp · frame 1126"), (1251 - c["start_frame"], "opens cupboard · 1251"),
         (1326 - c["start_frame"], "place · frame 1326")]
for i, (n, cap) in enumerate(picks):
    a = fig.add_axes([0.04 + i * 0.235, 0.43, 0.22, 0.38]); a.imshow(frame(ROOT / c["path"], n)); a.axis("off")
    a.set_title(cap, fontsize=12, color=MUTED, pad=4)
fig.text(0.04, 0.36, "Human annotator (EPIC)", fontsize=13, color=MUTED, weight="bold")
fig.text(0.04, 0.30, f"“{c['take_narration']}”   frames {c['take_start_frame']}–{c['take_stop_frame']}", fontsize=14)
fig.text(0.04, 0.25, f"“{c['put_narration']}”   frames {c['put_start_frame']}–{c['put_stop_frame']}", fontsize=14)
fig.text(0.50, 0.36, "Gemini's goal script", fontsize=13, color=MUTED, weight="bold")
for j, s in enumerate(script["steps"]):
    col = BAD if s["verb"]["canonical"] == "unsupported" else INK
    arg = s["args"]["object"] + (f" → {s['args']['target']}" if s["args"]["target"] else "")
    fig.text(0.50, 0.31 - j * 0.042, f"{s['t']['frame']}", fontsize=13, family="DejaVu Sans Mono", color=MUTED)
    fig.text(0.555, 0.31 - j * 0.042, s["verb"]["canonical"], fontsize=13, weight="bold", color=col)
    fig.text(0.70, 0.31 - j * 0.042, arg, fontsize=13)
fig.text(0.50, 0.31 - 5 * 0.042, f"“{script['language']['instruction']}”", fontsize=13, style="italic")
fig.text(0.04, 0.025, "Correct object, correct destination, grasp inside the human's take window. "
         "“Open cupboard” is flagged as not pick-and-place, as instructed.", fontsize=12, color=MUTED)
save(fig, "02_example_clip.png")

# 3. extraction accuracy --------------------------------------------------------------------------------------
rows = [("Order of actions right", summary["verb_sequence_correct"], None),
        ("Right object", summary["object_arg_accuracy"], (34, 45)),
        ("Right destination*", summary["target_arg_accuracy"], (20, 24)),
        ("Grasp time within 30 frames (0.6 s)", summary["grasp_boundary_tol@30"], None),
        ("Release time within 30 frames", summary["release_boundary_tol@30"], None)]
fig = plt.figure(figsize=(W, H))
title(fig, "Gemini reads pick-and-place from real kitchen video",
      f"45 EPIC-KITCHENS clips · gemini-3.8-flash · \\${summary['usd_total']:.2f} total (≈ \\$3 per 1,000 clips)")
ax = fig.add_axes([0.33, 0.17, 0.6, 0.62])
for i, (lab, (n, d), alt) in enumerate(rows):
    y = len(rows) - 1 - i
    if alt:
        ax.barh(y, alt[0] / alt[1] * 100, height=0.56, color="white", edgecolor=ACCENT_LIGHT, lw=1.5, ls="--")
    ax.barh(y, n / d * 100, height=0.56, color=ACCENT)
    ax.text(n / d * 100 + 1.2, y, f"{n / d:.0%}  ({n}/{d})", va="center", fontsize=14, color=INK)
    if alt:
        ax.text(alt[0] / alt[1] * 100 + 1.2, y - 0.37, f"{alt[0] / alt[1]:.0%} if tupperware = container",
                va="center", fontsize=10.5, color=MUTED)
ax.set_yticks(range(len(rows))); ax.set_yticklabels([r[0] for r in rows][::-1], fontsize=14)
ax.set_xlim(0, 115); ax.set_xticks([0, 25, 50, 75, 100]); ax.set_xticklabels(["0", "25%", "50%", "75%", "100%"])
ax.grid(axis="x", color=GRID, lw=0.8); ax.set_axisbelow(True)
for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
ax.tick_params(axis="y", length=0)
fig.text(0.04, 0.05, "Automatic, strict scoring against EPIC's human labels; hand-scoring pending.  "
         "*Destination scored on the 24 clips whose label names one.", fontsize=11.5, color=MUTED)
save(fig, "03_extraction_accuracy.png")

# 4. failure example ------------------------------------------------------------------------------------------
cid = "P02_116_4"; c = clips[cid]
s4 = json.loads((RUN / "scripts" / f"{cid}.json").read_text())
fig = plt.figure(figsize=(W, H))
title(fig, "Where it goes wrong: food identity", f"EPIC-KITCHENS {cid}: the same pie appears in 9 of the 45 clips")
for i, n in enumerate([20, c["n_frames"] // 2, c["n_frames"] - 40]):
    a = fig.add_axes([0.04 + i * 0.31, 0.36, 0.29, 0.44]); a.imshow(frame(ROOT / c["path"], n)); a.axis("off")
fig.text(0.04, 0.27, "Human:", fontsize=15, color=MUTED, weight="bold")
fig.text(0.15, 0.27, f"“{c['take_narration']}”  →  “{c['put_narration']}”", fontsize=15)
fig.text(0.04, 0.20, "Gemini:", fontsize=15, color=MUTED, weight="bold")
fig.text(0.15, 0.20, f"“{s4['language']['instruction']}”", fontsize=15, color=BAD)
fig.text(0.04, 0.07, "Other recurring failures: clips that start mid-action (no grasp seen), “lift” labelled as "
         "not pick-and-place,\nseveral objects in one clip. Timing, order and the spatula technique were right here.",
         fontsize=12, color=MUTED)
save(fig, "04_failure_example.png")

# 5. groundability --------------------------------------------------------------------------------------------
od = ground["summary"]["on_disk"]
fig = plt.figure(figsize=(W, H))
title(fig, "Most of what people handle exists in the simulator",
      "15,913 “take” actions in EPIC-KITCHENS, matched against 138 installed RoboCasa object types")
ax = fig.add_axes([0.37, 0.24, 0.56, 0.52])
bars = [("Picked-up object exists in sim", od["manipuland_weighted_by_take_segments"]),
        ("Whole clip usable, if “put down X”\nmeans “on the counter”", od["pair_script_groundable_default_counter"]),
        ("Whole clip usable, strict\n(destination must be named)", od["pair_script_groundable_strict"])]
for i, (lab, r) in enumerate(bars):
    y = len(bars) - 1 - i
    ax.barh(y, r["rate"] * 100, height=0.56, color=ACCENT if i < 2 else ACCENT_LIGHT)
    ax.text(r["rate"] * 100 + 1.2, y, f"{r['rate']:.0%}  ({r['n']:,}/{r['of']:,})", va="center", fontsize=14)
ax.set_yticks(range(len(bars))); ax.set_yticklabels([b[0] for b in bars][::-1], fontsize=13.5)
ax.set_xlim(0, 118); ax.set_xticks([0, 25, 50, 75, 100]); ax.set_xticklabels(["0", "25%", "50%", "75%", "100%"])
ax.grid(axis="x", color=GRID, lw=0.8); ax.set_axisbelow(True)
for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
ax.tick_params(axis="y", length=0)
fig.text(0.04, 0.10, f"71% of “put” actions never say where the object went ({od['puts_without_target_noun']['n']:,} of "
         f"{od['puts_without_target_noun']['of']:,}), so that choice sets the usable corpus size.", fontsize=13)
top = ", ".join(d["key"] for d in ground["top_discarded_manipulands_on_disk"][:6])
fig.text(0.04, 0.05, f"Most common unmatched objects: {top} (mostly soft or non-rigid items).", fontsize=12, color=MUTED)
save(fig, "05_groundability.png")

# 6. robot in sim ---------------------------------------------------------------------------------------------
vid = ROOT / "docs/sessions/s1-frames/demo_reach.mp4"
fig = plt.figure(figsize=(W, H))
title(fig, "The robot runs in a simulated kitchen", "RoboCasa365 kitchen, Franka Panda on RoboCasa's mobile base (base held still), lab RTX 4090")
for i, (n, cap) in enumerate([(0, "start"), (90, "move above object"), (170, "descend"), (240, "lift")]):
    im = frame(vid, n); im = im.crop((0, 0, im.width // 2, im.height))
    a = fig.add_axes([0.04 + i * 0.235, 0.22, 0.22, 0.55]); a.imshow(im); a.axis("off")
    a.set_title(cap, fontsize=13, color=MUTED, pad=4)
fig.text(0.04, 0.10, "Scripted reach with no grasp planning yet: the arm reaches the object but doesn't pick it up.\n"
         "Getting a reliable grasp is next session (S3).", fontsize=14)
save(fig, "06_robot_sim.png")

shutil.copy(vid, OUT / "07_robot_sim.mp4")
print("copied 07_robot_sim.mp4")
