"""Every tunable lives in config/. Code reads it here and nowhere else."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

# A source checkout finds config/ next to src/; an installed package (the Docker image) sets SDA_ROOT.
ROOT = Path(os.environ.get("SDA_ROOT") or Path(__file__).resolve().parents[3])
CONFIG = ROOT / "config"


def load_yaml(name: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((CONFIG / name).read_text())
    return data


@dataclass(frozen=True)
class Settings:
    world: dict[str, Any]
    engine: dict[str, Any]
    clients: dict[str, dict[str, Any]]


@cache
def settings() -> Settings:
    clients = {}
    for p in sorted((CONFIG / "clients").glob("*.yaml")):
        c = yaml.safe_load(p.read_text())
        clients[c["client"]] = c
    return Settings(world=load_yaml("world.yaml"), engine=load_yaml("engine.yaml"), clients=clients)


def config_hash() -> str:
    h = hashlib.sha256()
    for p in sorted(CONFIG.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(CONFIG)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:16]
