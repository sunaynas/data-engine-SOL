"""B5: Restormer motion deblurring (swz30/Restormer @ 68dc6ac, release v1.0 motion_deblurring.pth, MIT; GoPro-trained)
on one frame, full resolution, tiles of 720 px with 32 px overlap (the repo's demo.py recipe, copied below: pad to a
multiple of 8, average overlapping tiles). Also scores sharpness (variance of the Laplacian at 960x540, as
b5_sharpness.py) before and after. Run in the simfoundry env (torch, einops). Writes <out>.png and <out>.json.
"""
import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

REPO = Path.home() / "vla-recon/repos/Restormer"
WEIGHTS = Path.home() / "vla-recon/weights/restormer/motion_deblurring.pth"
ARCH = dict(inp_channels=3, out_channels=3, dim=48, num_blocks=[4, 6, 6, 8], num_refinement_blocks=4, heads=[1, 2, 4, 8],
            ffn_expansion_factor=2.66, bias=False, LayerNorm_type="WithBias", dual_pixel_task=False)


def sharp(im):
    import cv2
    g = cv2.cvtColor(np.asarray(im.resize((960, 540), Image.BILINEAR)), cv2.COLOR_RGB2GRAY)
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--tile", type=int, default=720)
    ap.add_argument("--tile-overlap", type=int, default=32)
    a = ap.parse_args()
    spec = importlib.util.spec_from_file_location("restormer_arch", REPO / "basicsr/models/archs/restormer_arch.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    model = mod.Restormer(**ARCH)
    model.load_state_dict(torch.load(WEIGHTS, map_location="cpu")["params"])
    model = model.cuda().eval()
    im = Image.open(a.image).convert("RGB")
    x = torch.from_numpy(np.asarray(im)).float().div(255).permute(2, 0, 1)[None].cuda()
    h0, w0 = x.shape[2:]
    m = 8
    H, W = ((h0 + m) // m) * m, ((w0 + m) // m) * m
    x = F.pad(x, (0, W - w0 if w0 % m else 0, 0, H - h0 if h0 % m else 0), "reflect")
    b, c, h, w = x.shape
    tile = min(a.tile, h, w)
    stride = tile - a.tile_overlap
    hs = list(range(0, h - tile, stride)) + [h - tile]
    ws = list(range(0, w - tile, stride)) + [w - tile]
    E = torch.zeros_like(x)
    Wt = torch.zeros_like(x)
    with torch.no_grad():
        for i in hs:
            for j in ws:
                p = model(x[..., i:i + tile, j:j + tile])
                E[..., i:i + tile, j:j + tile] += p
                Wt[..., i:i + tile, j:j + tile] += 1
    y = torch.clamp(E / Wt, 0, 1)[..., :h0, :w0]
    out = Image.fromarray((y[0].permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    out.save(a.out.with_suffix(".png"))
    rec = {"image": str(a.image), "model": "Restormer motion_deblurring.pth (v1.0)", "weights": str(WEIGHTS),
           "tile": tile, "tile_overlap": a.tile_overlap, "sharpness_before": round(sharp(im), 1),
           "sharpness_after": round(sharp(out), 1), "gpu_peak_alloc_mib": round(torch.cuda.max_memory_allocated() / 2**20)}
    a.out.with_suffix(".json").write_text(json.dumps(rec, indent=1))
    print(rec)


if __name__ == "__main__":
    main()
