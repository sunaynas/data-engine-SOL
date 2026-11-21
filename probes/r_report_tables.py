"""Print the markdown tables for reports/2026-11-23/report.md from run files (stdlib only)."""
import json
import sys
from pathlib import Path

R1 = Path("runs/r1-simfoundry-mjcf")
NEAREST = {"cutting board": "cutting_board", "wok": "pan", "frying pan (likely invented)": "pan",
           "colander+spatula": "colander", "dish rack": None, "rice cooker": None}


def t1():
    checks = {c["iter"]: c for c in json.loads((R1 / "mesh_check.json").read_text())}
    sizes = json.loads((R1 / "robocasa_sizes.json").read_text())
    print("| Object (SimFoundry iter) | Recon OBB, sorted (m) | RoboCasa category | Closest-size RoboCasa instance, sorted (m) | RoboCasa range of longest side (m), n | CoACD hulls |")
    print("|---|---|---|---|---|---|")
    for it, c in checks.items():
        cat = NEAREST[c["label"]]
        recon = c["visual_obb_extents_sorted_m"]
        if cat is None:
            row = ["none in RoboCasa", "—", "—"]
        else:
            ok = [r for r in sizes[cat] if "size_m" in r]
            best = min(ok, key=lambda r: sum(abs(a - b) for a, b in zip(sorted(r["size_m"], reverse=True), recon)))
            longs = [max(r["size_m"]) for r in ok]
            row = [cat, f'{best["model"]}: {" × ".join(f"{x:.3f}" for x in sorted(best["size_m"], reverse=True))}',
                   f"{min(longs):.3f}–{max(longs):.3f}, n={len(ok)}"]
        print(f'| {c["label"]} ({it}) | {" × ".join(f"{x:.3f}" for x in recon)} | {row[0]} | {row[1]} | {row[2]} | {c["n_hulls"]} |')
    print(f"\nFiles: `{R1}/mesh_check.json`, `{R1}/robocasa_sizes.json`\n")

    vs = ["raw", "fix", "fix_plane"]
    res = {v: json.loads((R1 / v / "settle.json").read_text()) for v in vs}
    print("| Object | Initial interpenetration, max (mm) [with] | Lowest point z at start (mm) | Displacement after 2 s: raw / fix / fix_plane (cm) | Max during settle: raw / fix / fix_plane (cm) | Rotation after 2 s: raw / fix / fix_plane (°) | Lift applied by fix (cm) |")
    print("|---|---|---|---|---|---|---|")
    lifts = {p["iter"]: p["lift_m"] for p in res["fix"]["placement"]}
    for i, o in enumerate(res["raw"]["objects"]):
        ob = {v: res[v]["objects"][i] for v in vs}
        pen = ", ".join(f"{k}:{v*1000:.1f}" for k, v in o["init_penetration_m"].items()) or "none"
        print(f'| {o["label"]} | {o["init_max_penetration_m"]*1000:.1f} [{pen}] | {o["init_lowest_point_z_m"]*1000:.1f} | '
              + " / ".join(f'{ob[v]["displacement_after_settle_m"]*100:.1f}' for v in vs) + " | "
              + " / ".join(f'{ob[v]["max_displacement_during_settle_m"]*100:.1f}' for v in vs) + " | "
              + " / ".join(f'{ob[v]["rotation_after_settle_deg"]:.0f}' for v in vs) + f' | {lifts[o["iter"]]*100:.1f} |')
    print("| **moved > 2 cm** | | | " + " / ".join(f'**{res[v]["n_moved_gt_2cm"]}/{res[v]["n_objects"]}**' for v in vs) + " | | | |")
    print(f"\no0..o5 = iter_0..iter_5; `support` = counter plane. Files: `{R1}/<variant>/settle.json`, `{R1}/camera_selfcheck.json`\n")


def t2():
    s = json.loads(Path("runs/r2-swap-board/swap.json").read_text())
    rc = s["robocasa"]
    print("| | Reconstructed board (SimFoundry) | RoboCasa `%s` (unscaled, category scale %.2f) |" % (rc["model"], rc["scale"]))
    print("|---|---|---|")
    print(f'| Size, sorted (m) | {" × ".join(f"{x:.3f}" for x in sorted(s["reconstructed_obb_extents_m"], reverse=True))} | {" × ".join(f"{x:.3f}" for x in sorted(rc["size_m"], reverse=True))} |')
    print(f'| Ratio RoboCasa / recon, sorted | | {" / ".join(map(str, s["size_ratio_sorted_robocasa_over_recon"]))} |')
    print(f'| Mass (kg) | {s["reconstructed_mass_kg_simfoundry"]} (SimFoundry) | {rc["mass_kg"]} (density {rc["density"]}) |')
    print(f'| Placed tilt from lying flat (°) | | {s["placed_tilt_from_upright_deg"]} |')
    print(f'| Initial interpenetration (mm) | | {", ".join(f"{k}: {v*1000:.1f}" for k, v in s["init_penetration_m"].items()) or "none"} |')
    print(f'| Displacement / rotation after 2 s | | {s["displacement_after_settle_m"]*100:.1f} cm / {s["rotation_after_settle_deg"]:.0f}° |')
    print(f'| Stays put (≤ 2 cm)? | | **{"yes" if s["stays_put"] else "no"}** |')
    print("\nFile: `runs/r2-swap-board/swap.json`\n")


if __name__ == "__main__":
    {"t1": t1, "t2": t2}[sys.argv[1]]()
