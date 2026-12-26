"""The merged ontology one group sees: platform subset + the group's instance and extension."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from tst import paths

PLATFORM_FILE = Path(__file__).with_name("platform_concepts.yaml")

# Roles whose values are never summed across rows (the semantic-layer rule).
NON_ADDITIVE = frozenset({"unit_price", "ratio_statistic", "probability", "rate_fraction"})


@dataclass
class Ontology:
    group: str
    classes: dict[str, dict] = field(default_factory=dict)     # name -> spec (+ "tier")
    roles: dict[str, dict] = field(default_factory=dict)       # name -> spec (+ "tier")
    relations: list[dict] = field(default_factory=list)
    in_scope: list[str] = field(default_factory=list)          # instance.yaml classes

    def ancestors(self, name: str) -> list[str]:
        out, cur, seen = [], self.classes.get(name, {}).get("parent"), set()
        while cur and cur not in seen:
            out.append(cur)
            seen.add(cur)
            cur = self.classes.get(cur, {}).get("parent")
        return out

    def is_a(self, name: str, other: str) -> bool:
        return name == other or other in self.ancestors(name)

    def edge_allowed(self, src: str, dst: str) -> bool:
        """A relation joins the two classes, in either direction (pf's topology rule)."""
        return any((self.is_a(src, r.get("domain")) and self.is_a(dst, r.get("range")))
                   or (self.is_a(src, r.get("range")) and self.is_a(dst, r.get("domain")))
                   for r in self.relations)

    def group_classes(self) -> list[str]:
        return sorted(k for k, v in self.classes.items() if v["tier"] == "group")

    def group_roles(self) -> list[str]:
        return sorted(k for k, v in self.roles.items() if v["tier"] == "group")


def platform() -> dict:
    return yaml.safe_load(PLATFORM_FILE.read_text(encoding="utf-8"))


def load(group: str) -> Ontology:
    base = paths.group_dir(group) / "ontology"
    inst = paths.load_yaml(base / "instance.yaml")
    ext = paths.load_yaml(base / "extension.yaml")
    plat = platform()
    o = Ontology(group=group, in_scope=list(inst.get("classes", []) or []))
    for k, v in (plat.get("classes") or {}).items():
        o.classes[k] = {**v, "tier": "platform"}
    for k, v in (plat.get("roles") or {}).items():
        o.roles[k] = {**v, "tier": "platform"}
    for k, v in (ext.get("classes") or {}).items():
        o.classes[k] = {**(v or {}), "tier": "group"}
    for k, v in (ext.get("roles") or {}).items():
        o.roles[k] = {**(v or {}), "tier": "group"}
    o.relations = list(ext.get("relations") or [])
    return o
