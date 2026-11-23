"""D2a: metric depth for a DROID external camera from its side-by-side stereo MP4, with FoundationStereo.

Follows SimFoundry's FoundationStereoBackend (simfoundry/pipeline/depth_backends.py) step for step: same checkpoint
(deps/FoundationStereo/pretrained_models/23-51-11), same settings as SimFoundry's configs (scale 0.5, valid_iters 32,
hiera 0, remove_invisible), depth = fx * baseline / disparity. Left image = first half of the frame.
Intrinsics: KarlP (left lens, cameraMatrix = [fx, cx, fy, cy]). Baseline: ZED 2 spec 0.12 m (not in the DROID files;
checked against the robot by probes/d2b_stereo_check.py).
Run in the simfoundry env.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import cv2
import imageio
import numpy as np
import torch
from omegaconf import OmegaConf

FS = Path(os.path.expanduser("~/vla-recon/repos/SimFoundry/deps/FoundationStereo"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-dir", required=True, type=Path)
    ap.add_argument("--karlp", required=True, type=Path)
    ap.add_argument("--frames", default="0")
    ap.add_argument("--baseline", type=float, default=0.12)
    ap.add_argument("--scale", type=float, default=0.5)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    meta = json.loads(next(args.episode_dir.glob("metadata_*.json")).read_text())
    ext = json.loads((args.karlp / "cam2base_extrinsics.json").read_text())[meta["uuid"]]
    serial = next(k for k in ext if k.isdigit())
    fx, cx, fy, cy = json.loads((args.karlp / "intrinsics.json").read_text())[meta["uuid"]][serial]["cameraMatrix"]

    sys.path.insert(0, str(FS))
    os.chdir(FS)  # FoundationStereo imports its own modules relative to its root
    from core.foundation_stereo import FoundationStereo
    from core.utils.utils import InputPadder

    ckpt = FS / "pretrained_models/23-51-11/model_best_bp2.pth"
    cfg = OmegaConf.load(ckpt.parent / "cfg.yaml")
    cfg.setdefault("vit_size", "vitl")
    cfg.update({"scale": args.scale, "hiera": 0, "valid_iters": 32, "remove_invisible": 1})
    model = FoundationStereo(cfg)
    model.load_state_dict(torch.load(ckpt, weights_only=False)["model"])
    model.cuda().eval()
    torch.autograd.set_grad_enabled(False)

    reader = imageio.get_reader(args.episode_dir / "recordings/MP4" / f"{serial}-stereo.mp4", "ffmpeg")
    mono = imageio.get_reader(args.episode_dir / "recordings/MP4" / f"{serial}.mp4", "ffmpeg")
    info = {"serial": serial, "baseline_m": args.baseline, "K_full": [fx, cx, fy, cy], "scale": args.scale, "frames": {}}
    for k in [int(s) for s in args.frames.split(",")]:
        f = reader.get_data(k)
        W = f.shape[1] // 2
        L, R = f[:, :W], f[:, W:]
        # is the plain MP4 (used by SimFoundry and KarlP) the left lens?
        m0 = mono.get_data(k).astype(float)
        info["frames"][k] = {"mono_vs_left_mean_abs": round(float(np.abs(m0 - L).mean()), 2),
                             "mono_vs_right_mean_abs": round(float(np.abs(m0 - R).mean()), 2)}
        l = cv2.resize(L, None, fx=args.scale, fy=args.scale)
        r = cv2.resize(R, None, fx=args.scale, fy=args.scale)
        h, w = l.shape[:2]
        t0 = torch.as_tensor(l).cuda().float()[None].permute(0, 3, 1, 2)
        t1 = torch.as_tensor(r).cuda().float()[None].permute(0, 3, 1, 2)
        pad = InputPadder(t0.shape, divis_by=32, force_square=False)
        t0, t1 = pad.pad(t0, t1)
        with torch.cuda.amp.autocast(True):
            disp = model.forward(t0, t1, iters=32, test_mode=True)
        disp = pad.unpad(disp.float()).cpu().numpy().reshape(h, w)
        xx = np.arange(w)[None].repeat(h, 0)
        disp[(xx - disp) < 0] = np.inf  # remove_invisible, as in SimFoundry
        depth = (fx * args.scale) * args.baseline / disp
        depth[(depth < 0) | (depth > 1e2) | ~np.isfinite(depth)] = 0
        np.save(args.out / f"depth_{k:03d}.npy", depth.astype(np.float32))  # at scale x full res, left camera
        cv2.imwrite(str(args.out / f"left_{k:03d}.png"), cv2.cvtColor(L, cv2.COLOR_RGB2BGR))
        v = np.clip(depth / 1.5, 0, 1)
        cv2.imwrite(str(args.out / f"depth_{k:03d}_vis.png"), (255 * (1 - v)).astype(np.uint8))
        ok = depth > 0
        info["frames"][k].update(valid_frac=round(float(ok.mean()), 3),
                                 depth_median_m=round(float(np.median(depth[ok])), 3),
                                 disp_median_px_at_scale=round(float(np.median(disp[np.isfinite(disp)])), 2))
    info["peak_torch_gpu_mib"] = round(torch.cuda.max_memory_allocated() / 2**20)
    (args.out / "stereo.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info))


if __name__ == "__main__":
    main()
