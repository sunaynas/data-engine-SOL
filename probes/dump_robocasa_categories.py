"""Dump RoboCasa object categories (category -> registries, models on disk) and fixture types to
data/robocasa_categories.json, so robot-free stages (ie_ground, S2 groundability) can read the list
without importing robocasa (CLAUDE.md rule 2). Run in the `ie` env from the repo root."""
import json
import subprocess
from pathlib import Path

import robocasa
from robocasa.models.fixtures.fixture import FixtureType
from robocasa.models.objects.kitchen_objects import OBJ_CATEGORIES, OBJ_GROUPS

DEFAULT_ENV_REGISTRIES = ["objaverse", "lightwheel"]  # Kitchen.__init__ obj_registries default

cats = {}
for name, regs in sorted(OBJ_CATEGORIES.items()):
    entry = {"registries": {}}
    for reg, oc in regs.items():
        entry["registries"][reg] = {"n_models_on_disk": len(oc.mjcf_paths)}
        entry.setdefault("types", list(oc.types) if isinstance(oc.types, tuple) else [oc.types])
        entry.setdefault("graspable", bool(oc.graspable))
    entry["declared_registries"] = sorted(regs)
    entry["on_disk_registries"] = sorted(r for r, v in entry["registries"].items() if v["n_models_on_disk"] > 0)
    entry["on_disk"] = bool(entry["on_disk_registries"])
    entry["usable_with_default_env_registries"] = any(
        entry["registries"].get(r, {}).get("n_models_on_disk", 0) > 0 for r in DEFAULT_ENV_REGISTRIES)
    cats[name] = entry

sha = subprocess.run(["git", "-C", str(Path(robocasa.__file__).parents[1]), "rev-parse", "HEAD"],
                     capture_output=True, text=True).stdout.strip()
out = {
    "robocasa_version": robocasa.__version__, "robocasa_sha": sha,
    "default_env_obj_registries": DEFAULT_ENV_REGISTRIES,
    "n_categories": len(cats),
    "n_categories_on_disk": sum(c["on_disk"] for c in cats.values()),
    "n_categories_usable_default_env": sum(c["usable_with_default_env_registries"] for c in cats.values()),
    "categories": cats,
    "fixture_types": {f.name.lower(): int(f.value) for f in FixtureType},
    "obj_groups": {k: sorted(v) for k, v in OBJ_GROUPS.items() if isinstance(v, (list, tuple, set))},
}
Path("data").mkdir(exist_ok=True)
Path("data/robocasa_categories.json").write_text(json.dumps(out, indent=1))
print({k: v for k, v in out.items() if k.startswith("n_") or k.startswith("robocasa")})
by_reg = {}
for c in cats.values():
    for r, v in c["registries"].items():
        d = by_reg.setdefault(r, [0, 0, 0]); d[0] += 1; d[1] += v["n_models_on_disk"] > 0; d[2] += v["n_models_on_disk"]
print("registry: [declared categories, categories with models on disk, models on disk]", by_reg)
