"""``curation/seeds.json``: the human-provided starting points per trait."""

import json
import re
from pathlib import Path

from .types import Seed

ROOT = Path(__file__).resolve().parents[3]
SEEDS_PATH = ROOT / "curation" / "seeds.json"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_") or "trait"


def load_seeds(path: Path = SEEDS_PATH) -> list[Seed]:
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    seeds = [Seed.model_validate(item) for item in data["traits"]]
    ids = [seed.trait_id for seed in seeds]
    if len(set(ids)) != len(ids):
        raise ValueError("seed trait ids must be unique")
    return seeds


def find_seed(name: str, seeds: list[Seed]) -> Seed | None:
    """Match the name against ids, names and synonyms, ignoring case and spacing."""
    wanted = {slug(name)}
    for seed in seeds:
        known = {seed.trait_id, slug(seed.name), *(slug(s) for s in seed.synonyms)}
        if wanted & known:
            return seed
    return None


def seed_for(name: str, seeds: list[Seed]) -> tuple[Seed, list[str]]:
    """The matching seed, or a bare one built from the name with a warning."""
    seed = find_seed(name, seeds)
    if seed is not None:
        return seed, []
    bare = Seed(trait_id=slug(name), name=" ".join(name.split()), category="health")
    return bare, [
        f"No seed for {name!r}: no known markers or papers; the category defaults "
        "to 'health' and discovery relies on the GWAS Catalog and Europe PMC alone."
    ]
