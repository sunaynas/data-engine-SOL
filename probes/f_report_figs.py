"""Report figures (Dec 18): replay success by condition, and the answer-key shift-search grids. Reads files on disk only."""
import json, glob, os
import numpy as np, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.patches import Patch
OUT = "results/2026-12-11/figures"; INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"; BLUE, ORANGE = "#257de0", "#f47230"
plt.rcParams.update({"font.size": 11, "axes.edgecolor": INK2, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK})

# 1. replay successes out of 8 (numbers from the condition tables, recon-fixes.md / report.md)
conds = ["A5 best\n(stereo)", "c11\nplane, rest\nupright", "c13\n+ contacts", "c15\n+ mesh\nwidth", "c16\n+ face and\nheading", "c17\n+ thin\ncolliders"]
plain = [0, 0, 0, 0, 1, 1]; assist = [0, 1, 1, 1, 2, 2]
fig, ax = plt.subplots(figsize=(9, 4.2)); x = np.arange(len(conds)); w = 0.36
for xs, v, c, lab in [(x - w/2 - .01, plain, BLUE, "plain"), (x + w/2 + .01, assist, ORANGE, "with grip assist")]:
    b = ax.bar(xs, v, w, color=c, label=lab, zorder=3)
    for xi, vi in zip(xs, v): ax.text(xi, vi + .12, str(vi), ha="center", va="bottom", color=INK, fontsize=10)
ax.set_xticks(x, conds, fontsize=9); ax.set_ylim(0, 8); ax.set_ylabel("episodes that succeed (of 8)")
ax.yaxis.grid(True, color=GRID, zorder=0); ax.set_axisbelow(True); [ax.spines[s].set_visible(False) for s in ("top", "right")]
ax.legend(frameon=False, loc="upper left"); ax.set_title("DROID replay from the video only, 8 episodes (2 have no scene and count as failures)", fontsize=11, loc="left", color=INK)
fig.tight_layout(); fig.savefig(f"{OUT}/replay_progress.png", dpi=150); plt.close(fig)

# 2. shift-search grids
cmap = matplotlib.colors.ListedColormap(["#efefef", "#84b9f3", "#1757ac"]); G = [i/100 for i in range(-4, 5)]
eps = sorted(glob.glob("runs/fix/shift_search/a5_*")); names = {"AUTOLab_2023-07-21_123845": "AUTOLab 12:38 (cup)", "AUTOLab_2023-07-21_124655": "AUTOLab 12:46 (cup)",
  "GuptaLab_2023-05-19_105941": "GuptaLab 10:59 (cube)", "GuptaLab_2023-05-19_110238": "GuptaLab 11:02 (cube)", "ILIAD_2023-05-07_162004": "ILIAD (marker)", "IRIS_2023-04-27_141413": "IRIS (pen)"}
fig, axs = plt.subplots(1, 6, figsize=(14, 3.6))
for ax, e in zip(axs, eps):
    k = os.path.basename(e)[3:]; M = np.zeros((9, 9))
    for i, dy in enumerate(G):
        for j, dx in enumerate(G):
            r = json.load(open(f"{e}/o_{dx:+.2f}_{dy:+.2f}/replay.json")); M[8 - i, j] = 2 if r["success"] else (1 if r["object_max_lift_m"] >= .05 else 0)
    ax.imshow(M, cmap=cmap, vmin=0, vmax=2, extent=[-4.5, 4.5, -4.5, 4.5])
    for t in np.arange(-4.5, 5, 1): ax.axhline(t, color="white", lw=1.5); ax.axvline(t, color="white", lw=1.5)
    ax.plot(0, 0, "o", ms=9, mfc="none", mec=INK, mew=1.5); ax.set_title(names[k], fontsize=10, color=INK)
    ax.set_xticks([-4, 0, 4]); ax.set_yticks([-4, 0, 4]); ax.tick_params(length=0, labelsize=8); [s.set_visible(False) for s in ax.spines.values()]
axs[0].set_ylabel("shift y (cm)"); fig.supxlabel("shift x (cm), world frame", fontsize=9, color=INK2, y=.13)
fig.legend(handles=[Patch(color="#1757ac", label="succeeds"), Patch(color="#84b9f3", label="lifted ≥ 5 cm, not placed"), Patch(color="#efefef", label="not lifted"),
    plt.Line2D([], [], marker="o", ls="", mfc="none", mec=INK, label="object where we placed it")], loc="lower center", bbox_to_anchor=(.5, .0), ncol=4, frameon=False, fontsize=9)
fig.suptitle("Answer-key check (diagnostic, not a result): replay with the object moved on a ±4 cm grid, plain grip", x=.01, ha="left", fontsize=11, color=INK)
fig.tight_layout(rect=(0, .17, 1, .93)); fig.savefig(f"{OUT}/shift_search_grid.png", dpi=150); plt.close(fig)
print("ok")
