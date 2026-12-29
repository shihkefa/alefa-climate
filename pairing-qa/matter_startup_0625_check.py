"""Emit the original actual-method Matter startup fixture for any host compiler."""
from pathlib import Path
import ast
import argparse

root = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--emit-cpp", type=Path, required=True)
a = p.parse_args()
old = ast.parse((Path(__file__).with_name("matter_startup_check.py")).read_text(encoding="utf-8"))
parts = {}
for node in old.body:
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        if node.targets[0].id in ("fixture", "checks"):
            parts[node.targets[0].id] = ast.literal_eval(node.value)
source = (root / "universal_c6_components/matter/matter_component.cpp").read_text(encoding="utf-8")
method = "void MatterComponent::dump_config() {" + source.split(
    "void MatterComponent::dump_config() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
a.emit_cpp.write_text(parts["fixture"] + method + parts["checks"], encoding="utf-8")
print("WROTE", a.emit_cpp)
