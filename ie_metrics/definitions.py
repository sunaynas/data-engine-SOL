"""Metric definitions and frozen lookup tables. Changing any definition or table bumps DEFINITIONS_VERSION
(CLAUDE.md rule 5). Reads files on disk only; never imported by the pipeline.

0.1.0 (S2): extraction scoring against EPIC take/put labels, and noun -> RoboCasa groundability.
"""
import ast
import math
import re
from functools import lru_cache
from pathlib import Path

DEFINITIONS_VERSION = "0.1.0"

# ---------------------------------------------------------------------------------------------
# Grounding tables (frozen). EPIC noun-class key -> ordered RoboCasa candidates.
# Branch "exact" = the same kind of object; "cousin" = a stand-in a pick-and-place would accept.
# The first candidate present in the registry set being scored wins, so on-disk scoring can fall back
# to an available category. Keys not listed go through exact-string, then fuzzy matching, then discard.
# ---------------------------------------------------------------------------------------------
MANIPULAND_TABLE = {
    # exact synonyms (EPIC key differs from the RoboCasa name, same object)
    "glass": ("exact", ["glass_cup", "wine_glass"]),
    "board:chopping": ("exact", ["cutting_board"]),
    "aubergine": ("exact", ["eggplant"]),
    "yoghurt": ("exact", ["yogurt"]),
    "courgette": ("exact", ["zucchini"]),
    "chilli": ("exact", ["chili_pepper"]),
    "peeler:potato": ("exact", ["peeler"]),
    "pin:rolling": ("exact", ["rolling_pin"]),
    "opener:bottle": ("exact", ["bottle_opener"]),
    "grater": ("exact", ["cheese_grater"]),
    "foil": ("exact", ["aluminum_foil"]),
    "flour": ("exact", ["flour_bag"]),
    "kettle": ("exact", ["kettle_non_electric"]),
    "scale": ("exact", ["digital_scale"]),
    "brush": ("exact", ["dish_brush"]),
    "oil": ("exact", ["olive_oil_bottle", "canola_oil", "oil_and_vinegar_bottle"]),
    "sausage": ("exact", ["sausage", "hot_dog"]),
    "vinegar": ("exact", ["vinegar", "oil_and_vinegar_bottle"]),
    "blender": ("exact", ["blender_jug"]),
    "juicer": ("exact", ["reamer"]),
    # cousins (a stand-in of the right shape/role)
    "lid": ("cousin", ["saucepan_lid"]),
    "container": ("cousin", ["tupperware"]),
    "liquid:washing": ("cousin", ["soap_dispenser", "condiment_bottle"]),
    "box": ("cousin", ["boxed_food"]),
    "package": ("cousin", ["boxed_food", "bagged_food"]),
    "bag": ("cousin", ["bagged_food"]),
    "bottle": ("cousin", ["water_bottle", "condiment_bottle"]),
    "water": ("cousin", ["water_bottle"]),
    "meat": ("cousin", ["steak", "pork_chop", "lamb_chop"]),
    "chicken": ("cousin", ["chicken_breast", "chicken_drumstick"]),
    "salt": ("cousin", ["salt_and_pepper_shaker", "shaker"]),
    "spice": ("cousin", ["shaker", "paprika", "cinnamon"]),
    "pepper": ("cousin", ["bell_pepper", "salt_and_pepper_shaker"]),
    "cutlery": ("cousin", ["fork", "spoon", "knife"]),
    "dough": ("cousin", ["cookie_dough_ball"]),
    "mat": ("cousin", ["placemat"]),
    "pasta": ("cousin", ["spaghetti_box"]),
    "sauce": ("cousin", ["condiment_bottle", "ketchup"]),
    "butter": ("cousin", ["butter_stick"]),
    "salad": ("cousin", ["lettuce"]),
    "sugar": ("cousin", ["sugar_cube"]),
    "sandwich": ("cousin", ["sandwich_bread"]),
    "spreads": ("cousin", ["jam", "peanut_butter"]),
}

# Never ground these as manipulands even if a string matcher would (fixtures, deformables, non-objects).
MANIPULAND_DENY = {
    "hob", "maker:coffee", "cloth", "towel", "towel:kitchen", "glove", "clothes", "paper", "napkin",
    "rubbish", "rest", "leaf", "food", "mixture", "skin", "hand", "tap", "cupboard", "drawer", "fridge",
    "oven", "sink", "top", "dishwasher", "microwave", "bin", "rack:drying", "light", "door",
}

# EPIC target key -> RoboCasa fixture type (fixture_types in data/robocasa_categories.json).
TARGET_FIXTURE_TABLE = {
    "cupboard": "cabinet", "top": "counter", "counter": "counter", "surface": "counter", "table": "dining_counter",
    "fridge": "fridge", "freezer": "fridge", "sink": "sink", "rack:drying": "dish_rack", "drawer": "drawer",
    "oven": "oven", "dishwasher": "dishwasher", "hob": "stove", "cooker": "stove", "maker:coffee": "coffee_machine",
    "shelf": "shelf", "microwave": "microwave", "toaster": "toaster", "kettle:electric": "electric_kettle",
    "tap": "sink", "processor:food": "blender",
}

# Object categories that can serve as a placement receptacle ("put onion in bowl").
RECEPTACLE_CATEGORIES = {
    "bowl", "plate", "pan", "pot", "saucepan", "tray", "oven_tray", "baking_sheet", "cutting_board", "cup", "mug",
    "glass_cup", "jug", "jug_wide_opening", "pitcher", "measuring_cup", "tupperware", "colander", "strainer",
    "basket", "jar", "kettle_non_electric", "teapot", "blender_jug", "placemat", "boxed_food",
}

DEFAULT_TARGET_FIXTURE = "counter"  # used only by the lenient target rate, for puts with no target noun
FUZZY_MIN_SCORE = 90                # rapidfuzz fuzz.ratio on normalized names; mostly catches plurals
FUZZY_MIN_LEN = 4


def _norm(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _key_variants(key):
    """EPIC 'board:chopping' -> {'board_chopping', 'chopping_board', 'board'}."""
    parts = key.split(":")
    out = {_norm(key), _norm(" ".join(reversed(parts)))}
    return out


def ground_manipuland(key, categories):
    """EPIC noun-class key -> (branch, category|None). `categories` is the allowed category-name set."""
    from rapidfuzz import fuzz

    if key in MANIPULAND_DENY:
        return "discarded", None
    if key in MANIPULAND_TABLE:
        branch, cands = MANIPULAND_TABLE[key]
        for c in cands:
            if c in categories:
                return branch, c
        return "discarded", None
    for v in _key_variants(key):
        if v in categories:
            return "exact", v
    best = None
    for v in _key_variants(key):
        if len(v) < FUZZY_MIN_LEN:
            continue
        for c in categories:
            s = fuzz.ratio(v, c)
            if s >= FUZZY_MIN_SCORE and (best is None or s > best[0]):
                best = (s, c)
    if best:
        return "cousin", best[1]
    return "discarded", None


def ground_target(key, categories, fixtures):
    """EPIC target key -> (branch, kind, name). kind is 'fixture' or 'object'."""
    if key in TARGET_FIXTURE_TABLE and TARGET_FIXTURE_TABLE[key] in fixtures:
        return "exact", "fixture", TARGET_FIXTURE_TABLE[key]
    branch, cat = ground_manipuland(key, categories & RECEPTACLE_CATEGORIES)
    if cat is not None:
        return branch, "object", cat
    return "discarded", None, None


# ---------------------------------------------------------------------------------------------
# Extraction scoring (Stage A vs EPIC take/put labels)
# ---------------------------------------------------------------------------------------------
BOUNDARY_TOLERANCES = (5, 15, 30)  # frames, source-video fps
_ARTICLES = re.compile(r"^(the|a|an|some|this|that|his|her|their|its)\s+")


@lru_cache(maxsize=None)
def epic_noun_lookup(noun_classes_csv):
    """instance string (normalized) -> noun class id, from the `instances` column of EPIC_100_noun_classes.csv."""
    import csv

    lut = {}
    with open(noun_classes_csv) as f:
        for row in csv.DictReader(f):
            cid = int(row["id"])
            for inst in ast.literal_eval(row["instances"]) + [row["key"]]:
                for v in _key_variants(inst):
                    lut.setdefault(v, cid)
    return lut


def _singular(w):
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith(("ches", "shes", "sses", "xes", "oes")):
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def noun_to_epic_class(noun, noun_classes_csv):
    """Free-text noun -> EPIC noun class id, or None. Tries the full phrase, then the head (last) word."""
    if not noun:
        return None
    lut = epic_noun_lookup(str(noun_classes_csv))
    words = _ARTICLES.sub("", noun.lower().strip()).split()
    if not words:
        return None
    words[-1] = _singular(words[-1])
    for cand in (" ".join(words), " ".join(words[-2:]), words[-1]):
        c = lut.get(_norm(cand))
        if c is not None:
            return c
    return None


def _first(steps, canonical):
    return next((s for s in steps if s["verb"]["canonical"] == canonical), None)


def score_clip(script, pair, noun_classes_csv):
    """One metrics row for one clip. `script` is a GoalScript dict (or None if extraction failed);
    `pair` is the clips.jsonl record. Every clip gets a row; failures score as wrong, never as missing."""
    row = {"unit_id": pair["clip_id"], "definitions_version": DEFINITIONS_VERSION}
    steps = (script or {}).get("steps") or []
    row["script_valid"] = script is not None
    row["n_steps"] = len(steps)
    row["n_unsupported_steps"] = sum(s["verb"]["canonical"] == "unsupported" for s in steps)

    grasp, place, release = _first(steps, "grasp"), _first(steps, "place"), _first(steps, "release")
    row["verb_sequence_correct"] = bool(
        grasp and place and steps.index(grasp) < steps.index(place) and grasp["t"]["frame"] <= place["t"]["frame"])

    obj_noun = (grasp or {}).get("args", {}).get("object") or next(
        (s["args"].get("object") for s in steps if s["args"].get("object")), None)
    obj_cls = noun_to_epic_class(obj_noun, noun_classes_csv)
    row.update(pred_object=obj_noun, pred_object_class=obj_cls, gt_object_class=pair["noun_class"],
               object_arg_correct=obj_cls == pair["noun_class"])

    gt_targets = [c for c in pair["put_all_noun_classes"] if c != pair["noun_class"]]
    tgt_noun = (place or {}).get("args", {}).get("target") or next(
        (s["args"].get("target") for s in steps if s["args"].get("target")), None)
    tgt_cls = noun_to_epic_class(tgt_noun, noun_classes_csv)
    row.update(pred_target=tgt_noun, pred_target_class=tgt_cls, gt_target_classes=gt_targets,
               target_labelled=bool(gt_targets),
               target_arg_correct=(tgt_cls in gt_targets) if gt_targets else None)

    # boundaries, in source-video frames. Missing step => infinite error (counts as a miss at every k).
    if grasp:
        f = grasp["t"]["frame"]
        lo, hi = pair["take_start_frame"], pair["take_stop_frame"]
        row["grasp_err_frames"] = 0 if lo <= f <= hi else min(abs(f - lo), abs(f - hi))
    else:
        row["grasp_err_frames"] = math.inf
    rel = release or place
    row["release_err_frames"] = abs(rel["t"]["frame"] - pair["put_stop_frame"]) if rel else math.inf
    for k in BOUNDARY_TOLERANCES:
        row[f"grasp_within_{k}"] = row["grasp_err_frames"] <= k
        row[f"release_within_{k}"] = row["release_err_frames"] <= k
    return row


def aggregate(rows):
    """Run-level numbers, each with its denominator."""
    n = len(rows)
    steps = sum(r["n_steps"] for r in rows)
    lab = [r for r in rows if r["target_labelled"]]
    out = {
        "definitions_version": DEFINITIONS_VERSION,
        "clips": n,
        "script_valid_rate": (sum(r["script_valid"] for r in rows), n),
        "verb_sequence_correct": (sum(r["verb_sequence_correct"] for r in rows), n),
        "unsupported_verb_rate": (sum(r["n_unsupported_steps"] for r in rows), steps),
        "object_arg_accuracy": (sum(r["object_arg_correct"] for r in rows), n),
        "target_arg_accuracy": (sum(bool(r["target_arg_correct"]) for r in lab), len(lab)),
    }
    for k in BOUNDARY_TOLERANCES:
        out[f"grasp_boundary_tol@{k}"] = (sum(r[f"grasp_within_{k}"] for r in rows), n)
        out[f"release_boundary_tol@{k}"] = (sum(r[f"release_within_{k}"] for r in rows), n)
    return out
