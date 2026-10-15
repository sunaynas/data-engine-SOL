"""Stage 0 pairing: take -> next put of the same noun_class in the same video (protocol §3).

Verb families are matched by class *key* from EPIC_100_verb_classes.csv, never by hard-coded ID.
"""
import ast
from pathlib import Path

import pandas as pd

ANN = Path("data/epic/annotations")
TAKE_KEYS = ("take", "remove")   # retrieve-category verbs that are a pick
PUT_KEYS = ("put", "insert")     # leave-category verbs that are a place
MIN_SPAN_S, MAX_SPAN_S = 2.0, 10.0


def verb_ids(keys):
    vc = pd.read_csv(ANN / "EPIC_100_verb_classes.csv")
    found = vc[vc["key"].isin(keys)]
    assert set(found["key"]) == set(keys), f"missing verb keys: {set(keys) - set(found['key'])}"
    return dict(zip(found["key"], found["id"]))


def load_pairs():
    """All take/put pairs in EPIC_100_train.csv (span filter applied, every candidate counted)."""
    tr = pd.read_csv(ANN / "EPIC_100_train.csv")
    fps = pd.read_csv(ANN / "EPIC_100_video_info.csv").set_index("video_id")["fps"]
    take_ids, put_ids = verb_ids(TAKE_KEYS), verb_ids(PUT_KEYS)
    tr = tr[tr["verb_class"].isin(list(take_ids.values()) + list(put_ids.values()))].copy()
    tr["is_take"] = tr["verb_class"].isin(take_ids.values())
    tr = tr.sort_values(["video_id", "start_frame", "stop_frame"])

    rows, n_takes, n_no_put = [], 0, 0
    for (vid, noun), g in tr.groupby(["video_id", "noun_class"], sort=False):
        recs = g.to_dict("records")
        for i, t in enumerate(recs):
            if not t["is_take"]:
                continue
            n_takes += 1
            put = next((p for p in recs[i + 1:] if not p["is_take"]), None)
            if put is None:
                n_no_put += 1
                continue
            span_s = (put["stop_frame"] - t["start_frame"]) / fps[vid]
            rows.append({
                "video_id": vid, "participant_id": t["participant_id"], "fps": float(fps[vid]),
                "take_narration_id": t["narration_id"], "put_narration_id": put["narration_id"],
                "take_narration": t["narration"], "put_narration": put["narration"],
                "take_start_frame": int(t["start_frame"]), "take_stop_frame": int(t["stop_frame"]),
                "put_start_frame": int(put["start_frame"]), "put_stop_frame": int(put["stop_frame"]),
                "noun_class": int(noun), "take_noun": t["noun"],
                "put_all_noun_classes": ast.literal_eval(put["all_noun_classes"]),
                "put_all_nouns": ast.literal_eval(put["all_nouns"]),
                "span_s": span_s,
            })
    df = pd.DataFrame(rows)
    # if several takes reach the same put, keep the latest take (the one actually followed by the put)
    n_raw = len(df)
    df = df.sort_values("take_start_frame").drop_duplicates("put_narration_id", keep="last")
    stats = {"takes": n_takes, "takes_without_later_put": n_no_put, "pairs_raw": n_raw,
             "pairs_dedup_by_put": len(df)}
    df = df[(df["span_s"] >= MIN_SPAN_S) & (df["span_s"] <= MAX_SPAN_S)]
    stats["pairs_in_span"] = len(df)
    return df.reset_index(drop=True), stats, take_ids, put_ids


if __name__ == "__main__":
    df, stats, take_ids, put_ids = load_pairs()
    print("take ids", take_ids, "put ids", put_ids)
    print(stats)
    info = pd.read_csv(ANN / "EPIC_100_video_info.csv").set_index("video_id")
    per = df.groupby("video_id").size().rename("pairs").to_frame()
    per["duration_s"] = info.loc[per.index, "duration"]
    per["resolution"] = info.loc[per.index, "resolution"]
    per["pairs_per_min"] = per["pairs"] / per["duration_s"] * 60
    print(per.sort_values("pairs", ascending=False).head(15))
    print(per[per["pairs"] >= 8].sort_values("pairs_per_min", ascending=False).head(25))
