"""S2(a) / protocol §3 Stage 0: choose take->put pairs from the downloaded videos, cut each with ~1 s padding,
write data/probe/clips.jsonl. Clip frame 0 is source frame `start_frame` exactly (seek = start_frame / fps,
re-encoded, same fps), so clip-relative seconds convert back to source frames without drift.

Frugal on a shared box: one ffmpeg at a time, 2 threads, niced, 480p, no audio.
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from s2_pairs import load_pairs  # noqa: E402

VIDEO_ROOT = Path("data/epic/videos/EPIC-KITCHENS")
CLIP_DIR = Path("data/probe/clips")
N_CLIPS = 45
PAD_S = 1.0


def video_path(vid):
    return VIDEO_ROOT / vid.split("_")[0] / "videos" / f"{vid}.MP4"


def select(df):
    """Round-robin over videos (in take order), preferring noun classes not yet picked, up to N_CLIPS."""
    by_vid = {v: g.sort_values("take_start_frame").to_dict("records") for v, g in df.groupby("video_id")}
    picked, seen_nouns = [], set()
    while len(picked) < N_CLIPS and any(by_vid.values()):
        for vid in sorted(by_vid):
            q = by_vid[vid]
            if not q or len(picked) >= N_CLIPS:
                continue
            i = next((j for j, r in enumerate(q) if r["noun_class"] not in seen_nouns), 0)
            r = q.pop(i)
            seen_nouns.add(r["noun_class"])
            picked.append(r)
    return sorted(picked, key=lambda r: (r["video_id"], r["take_start_frame"]))


def n_frames(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                          "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True)
    return int(out.stdout.strip())


def main():
    df, stats, _, _ = load_pairs()
    have = {v for v in df["video_id"].unique() if video_path(v).exists()}
    df = df[df["video_id"].isin(have)]
    print(f"videos on disk: {sorted(have)}; pairs in span on them: {len(df)}")
    CLIP_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for r in select(df):
        fps = r["fps"]
        start = max(0, r["take_start_frame"] - round(PAD_S * fps))
        end = r["put_stop_frame"] + round(PAD_S * fps)
        clip_id = r["take_narration_id"]
        out = CLIP_DIR / f"{clip_id}.mp4"
        if not out.exists():
            subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-y", "-ss", f"{start / fps:.6f}",
                            "-i", str(video_path(r["video_id"])), "-frames:v", str(end - start + 1),
                            "-vf", "scale=-2:480", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
                            "-threads", "2", str(out)], check=True)
        n = n_frames(out)
        rows.append({
            "clip_id": clip_id, "path": str(out), "video_id": r["video_id"], "participant_id": r["participant_id"],
            "fps": fps, "start_frame": int(start), "end_frame": int(start + n - 1), "n_frames": n,
            **{k: r[k] for k in ("take_narration_id", "put_narration_id", "take_narration", "put_narration",
                                 "take_start_frame", "take_stop_frame", "put_start_frame", "put_stop_frame",
                                 "noun_class", "take_noun", "put_all_noun_classes", "put_all_nouns", "span_s")},
        })
        print(f"{clip_id:16s} {r['take_narration']!r:28s} -> {r['put_narration']!r:34s} {n} frames")
    Path("data/probe/clips.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
    print(f"wrote {len(rows)} clips; pair stats {stats}")


if __name__ == "__main__":
    main()
