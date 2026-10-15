"""Layer 2 of build-plan §2.3: robot-free packages never import a simulator or robot stack."""
import ast
from pathlib import Path

FORBIDDEN = {"robosuite", "robocasa", "mujoco", "mimicgen", "robomimic", "lerobot", "curobo", "ompl"}
ROOT = Path(__file__).resolve().parents[1]


def test_no_simulator_imports_upstream():
    for pkg in ("ie_core", "ie_extract", "ie_ground"):
        for path in (ROOT / pkg).rglob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                mods = ([a.name for a in node.names] if isinstance(node, ast.Import)
                        else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                for m in mods:
                    assert m.split(".")[0] not in FORBIDDEN, f"{path}: imports {m}"
