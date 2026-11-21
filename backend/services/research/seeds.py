"""``curation/seeds.json``: the human-provided starting points per trait.

The curator builds a seed from a short form and from the run's suggestions
(``apply_suggestions``); ``save_seed`` writes it back in the file's own
layout, one field per line. ``WHOAMI_SEEDS_PATH`` points at another file
(tests, experiments)."""

import json
import os
import re
from pathlib import Path
from typing import Any

from .types import Effect, Seed, Suggestion

ROOT = Path(__file__).resolve().parents[3]
SEEDS_PATH = ROOT / "curation" / "seeds.json"


def seeds_path() -> Path:
    return Path(os.environ.get("WHOAMI_SEEDS_PATH") or SEEDS_PATH)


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


def apply_suggestions(seed: Seed, accepted: list[Suggestion]) -> Seed:
    """The seed with the accepted suggestions added; nothing else changes. An
    allele name needs the letter the curator chose; an effect needs a result
    for each genotype, and replaces any declared effect."""
    update: dict[str, Any] = {
        "rsids": list(seed.rsids),
        "pmids": list(seed.pmids),
        "gwas_terms": list(seed.gwas_terms),
        "phenotype_terms": list(seed.phenotype_terms),
        "allele_aliases": {k: dict(v) for k, v in seed.allele_aliases.items()},
    }
    fields = {
        "marker": "rsids",
        "paper": "pmids",
        "gwas_term": "gwas_terms",
        "phenotype_term": "phenotype_terms",
    }
    for suggestion in accepted:
        if suggestion.kind == "effect":
            if suggestion.rsid is None or suggestion.letter is None:
                raise ValueError(f"effect {suggestion.value}: choose its marker first")
            if suggestion.results is None:
                raise ValueError(
                    f"effect {suggestion.value}: enter a result for each genotype"
                )
            update["effect"] = Effect(
                rsid=suggestion.rsid,
                allele=suggestion.letter,
                results=suggestion.results,
                pmid=suggestion.pmid,
            ).model_dump(exclude_none=True)
            continue
        if suggestion.kind == "allele_alias":
            if suggestion.rsid is None or suggestion.letter is None:
                raise ValueError(
                    f"allele name {suggestion.value}: choose its marker and letter"
                )
            names = update["allele_aliases"].setdefault(suggestion.rsid, {})
            names[suggestion.value] = suggestion.letter
            continue
        values: list[str] = update[fields[suggestion.kind]]
        if suggestion.value not in values:
            values.append(suggestion.value)
    return Seed.model_validate({**seed.model_dump(), **update})


def save_seed(seed: Seed, path: Path) -> None:
    """Replace the seed with the same id, or add it; the other seeds and the
    file's notes stay as they are."""
    data: dict[str, Any] = (
        json.loads(path.read_text(encoding="utf-8"))
        if path.is_file()
        else {"version": 1, "traits": []}
    )
    entry = seed.model_dump(mode="json", exclude_defaults=True)
    entry["trait_id"], entry["category"] = seed.trait_id, seed.category
    traits = [t for t in data["traits"] if t.get("trait_id") != seed.trait_id]
    index = next(
        (i for i, t in enumerate(data["traits"]) if t.get("trait_id") == seed.trait_id),
        len(traits),
    )
    traits.insert(index, entry)
    data["traits"] = traits
    for item in traits:
        Seed.model_validate(item)
    path.write_text(dump_seeds(data), encoding="utf-8", newline="\n")


def dump_seeds(data: dict[str, Any]) -> str:
    """The seeds file as people edit it: one trait field per line, lists and
    objects on that line."""

    def inline(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    head = [f"  {inline(k)}: {inline(v)}" for k, v in data.items() if k != "traits"]
    traits = []
    for trait in data["traits"]:
        fields = ",\n".join(f"      {inline(k)}: {inline(v)}" for k, v in trait.items())
        traits.append("    {\n" + fields + "\n    }")
    body = ",\n".join([*head, '  "traits": [\n' + ",\n".join(traits) + "\n  ]"])
    return "{\n" + body + "\n}\n"
