"""Task C: convert successful raw episodes to a LeRobot dataset, in the same layout as RoboCasa's own
robocasa/scripts/dataset_scripts/convert_hdf5_lerobot.py (features, h264, extras/episode_*/). Then reopen it with
LeRobotDataset and check shapes. Uses the simfoundry env, the only env here with lerobot (0.3.4); imports no simulator.

Failed rollouts stay in raw/ and are not put in the dataset. Action and state orders come from RoboCasa's
PandaOmron_modality.json. Actions keep raw robosuite gripper sign (-1 open, +1 close), as RoboCasa's converter does.
"""
import argparse
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
from lerobot.datasets.lerobot_dataset import LeRobotDataset
from lerobot.datasets.utils import write_info
from lerobot.datasets.video_utils import encode_video_frames

FPS = 20
CAMS = ("robot0_agentview_left", "robot0_eye_in_hand", "robot0_agentview_right")  # order of frames.npy axis 1
VIDEO_INFO = {"video.fps": FPS, "video.codec": "h264", "video.pix_fmt": "yuv420p", "video.is_depth_map": False, "has_audio": False}
HDF5_ACTION = {"end_effector_position": (0, 3), "end_effector_rotation": (3, 6), "gripper_close": (6, 7), "base_motion": (7, 11), "control_mode": (11, 12)}


class H264Dataset(LeRobotDataset):
    """Same override as robocasa.utils.lerobot_utils.LerobotDatasetWrapper, without importing robocasa."""

    def encode_episode_videos(self, episode_index):
        for key in self.meta.video_keys:
            video_path = self.root / self.meta.get_video_file_path(episode_index, key)
            if video_path.is_file():
                continue
            img_dir = self._get_image_file_path(episode_index=episode_index, image_key=key, frame_index=0).parent
            encode_video_frames(img_dir, video_path, self.fps, overwrite=True, vcodec="h264", pix_fmt="yuv420p", crf=23, g=None, fast_decode=0)
            shutil.rmtree(img_dir)
        if len(self.meta.video_keys) > 0 and episode_index == 0:
            self.meta.update_video_info()
            write_info(self.meta.info, self.meta.root)


def decode(path):
    """Yields (3, 256, 256, 3) per step from the side-by-side lossless video."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "2", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    size = 256 * 768 * 3
    while True:
        buf = p.stdout.read(size)
        if len(buf) < size:
            p.wait()
            return
        yield np.frombuffer(buf, np.uint8).reshape(256, 768, 3).reshape(256, 3, 256, 3).transpose(1, 0, 2, 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/c-goalscript-exec")
    ap.add_argument("--modality", default="third_party/robocasa/robocasa/models/assets/groot_dataset_assets/PandaOmron_modality.json")
    ap.add_argument("--keep-frames", action="store_true")
    args = ap.parse_args()
    run = Path(args.run).resolve()
    root = run / "episodes" / "lerobot"
    if root.exists():
        shutil.rmtree(root)
    modality = json.loads(Path(args.modality).read_text())["action"]
    frame_files = sorted(run.glob("raw/*/seed*/frames_lossless.mkv"), key=lambda p: (p.parts[-3], int(p.parts[-2][4:])))
    img = {"dtype": "video", "shape": (256, 256, 3), "names": ["height", "width", "channel"], "video_info": VIDEO_INFO}
    ds = H264Dataset.create(
        repo_id="local/c-goalscript-exec", root=root, robot_type="PandaOmron", fps=FPS,
        features={**{f"observation.images.{c}": img for c in CAMS},
                  "annotation.human.task_description": {"dtype": "int64", "shape": (1,)},
                  "annotation.human.task_name": {"dtype": "int64", "shape": (1,)},
                  "observation.state": {"dtype": "float64", "shape": (16,)},
                  "action": {"dtype": "float64", "shape": (12,)},
                  "next.reward": {"dtype": "float32", "shape": (1,)},
                  "next.done": {"dtype": "bool", "shape": (1,)}},
        image_writer_threads=4, image_writer_processes=0,
    )
    langs = {}
    index = []
    for ep, fp in enumerate(frame_files):
        raw = fp.parent
        frames = decode(fp)
        low = np.load(raw / "lowdim.npz")
        script = json.loads((raw / "goal_script.json").read_text())
        lang = script["language"]["instruction"]
        tid = langs.setdefault(lang, len(langs))
        action = np.zeros_like(low["action"])
        for key, (a, b) in HDF5_ACTION.items():
            action[:, modality[key]["start"]:modality[key]["end"]] = low["action"][:, a:b]
        T = len(action)
        for i, images in enumerate(frames):
            frame = {f"observation.images.{c}": np.array(images[k]) for k, c in enumerate(CAMS)}
            frame.update({"observation.state": low["state"][i], "action": action[i],
                          "annotation.human.task_description": np.array([tid], dtype=np.int64),
                          "annotation.human.task_name": np.array([tid], dtype=np.int64),
                          "next.reward": np.array([low["reward"][i]], dtype=np.float32),
                          "next.done": np.array([i == T - 1], dtype=bool)})
            ds.add_frame(frame, task=lang)
        assert i == T - 1, f"{fp}: {i + 1} frames, {T} actions"
        ds.save_episode()
        extras = root / "extras" / f"episode_{ep:06d}"
        extras.mkdir(parents=True, exist_ok=True)
        for name in ("model.xml.gz", "ep_meta.json", "states.npz", "goal_script.json", "result.json"):
            shutil.copy(raw / name, extras / name)
        index.append({"episode_index": ep, "script_id": script["script_id"], "seed": int(raw.name[4:]), "n_frames": T})
        print(index[-1], flush=True)
    (root / "extras" / "index.jsonl").write_text("".join(json.dumps(r) + "\n" for r in index))
    if (root / "images").exists():
        shutil.rmtree(root / "images")

    check = LeRobotDataset("local/c-goalscript-exec", root=root)
    item = check[0]
    report = {"lerobot_codebase_version": check.meta.info["codebase_version"], "total_episodes": check.num_episodes, "total_frames": check.num_frames,
              "shapes": {k: list(item[k].shape) for k in item if hasattr(item[k], "shape")}, "features": sorted(check.features)}
    (run / "lerobot_check.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))
    assert item["observation.state"].shape == (16,) and item["action"].shape == (12,)
    if not args.keep_frames:
        for fp in frame_files:
            fp.unlink()


if __name__ == "__main__":
    main()
