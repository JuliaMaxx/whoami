import shutil
from pathlib import Path

import pytest

from backend.services.research.seeds import (
    SEEDS_PATH,
    apply_suggestions,
    find_seed,
    load_seeds,
    save_seed,
    seed_for,
    seeds_path,
    slug,
)
from backend.services.research.types import Seed, Suggestion


def test_seed_file_includes_the_original_traits_with_markers() -> None:
    seeds = load_seeds()
    ids = [seed.trait_id for seed in seeds]
    assert {
        "alcohol_flush",
        "lactose_intolerance",
        "caffeine_metabolism",
        "eye_color",
        "bitter_taste",
    } <= set(ids)
    assert len(ids) == len(set(ids)), "seed ids must be unique"
    assert all(seed.rsids and seed.pmids for seed in seeds)


def test_names_and_synonyms_find_a_seed() -> None:
    seeds = load_seeds()
    assert find_seed("Lactose digestion ability", seeds) is not None
    assert find_seed("lactase persistence", seeds).trait_id == "lactose_intolerance"  # type: ignore[union-attr]
    assert find_seed("ALCOHOL  flushing", seeds).trait_id == "alcohol_flush"  # type: ignore[union-attr]
    assert find_seed("Hair curl", seeds) is None


def test_unknown_trait_gets_a_bare_seed_and_a_warning() -> None:
    seed, warnings = seed_for("Hair curl", load_seeds())
    assert seed.trait_id == "hair_curl" and seed.rsids == []
    assert warnings and "No seed" in warnings[0]
    assert slug("  Eye  Colour! ") == "eye_colour"


def test_accepted_suggestions_are_saved_and_nothing_else(tmp_path: Path) -> None:
    path = tmp_path / "seeds.json"
    shutil.copy(SEEDS_PATH, path)
    before = {s.trait_id: s for s in load_seeds(path)}
    caffeine = before["caffeine_metabolism"]
    accepted = [
        Suggestion(kind="phenotype_term", value="slow caffeine metabolizer"),
        Suggestion(kind="allele_alias", value="*1F", rsid="rs762551", letter="C"),
        Suggestion(kind="paper", value="39613205"),
    ]
    save_seed(apply_suggestions(caffeine, accepted), path)
    after = {s.trait_id: s for s in load_seeds(path)}
    changed = after["caffeine_metabolism"]
    assert changed.phenotype_terms[-1] == "slow caffeine metabolizer"
    assert changed.allele_aliases["rs762551"]["*1F"] == "C"
    assert changed.pmids[-1] == "39613205"
    assert changed.rsids == caffeine.rsids and changed.name == caffeine.name
    assert {k: v for k, v in after.items() if k != "caffeine_metabolism"} == {
        k: v for k, v in before.items() if k != "caffeine_metabolism"
    }
    assert list(after) == list(before), "the order of traits is kept"
    with pytest.raises(ValueError, match="choose its marker and letter"):
        apply_suggestions(caffeine, [Suggestion(kind="allele_alias", value="*2")])


def test_the_accept_command_saves_only_what_is_answered_yes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import datetime, timezone

    from backend.services.research.__main__ import accept_main
    from backend.services.research.types import RunInputs, RunRecord

    path = tmp_path / "seeds.json"
    shutil.copy(SEEDS_PATH, path)
    monkeypatch.setenv("WHOAMI_SEEDS_PATH", str(path))
    caffeine = {s.trait_id: s for s in load_seeds(path)}["caffeine_metabolism"]
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    record = RunRecord(
        run_id="caffeine-test",
        trait_id="caffeine_metabolism",
        trait_name=caffeine.name,
        started_at=datetime.now(timezone.utc),
        suggestions=[
            Suggestion(kind="phenotype_term", value="slow caffeine metabolizer"),
            Suggestion(kind="allele_alias", value="*1F", rsid="rs762551", letter="A"),
            Suggestion(kind="paper", value="39613205"),
        ],
    )
    (run_dir / "run.json").write_text(record.model_dump_json(), encoding="utf-8")
    (run_dir / "inputs.json").write_text(
        RunInputs(seed=caffeine, limit=10).model_dump_json(), encoding="utf-8"
    )
    answers = iter(["n", "y", "c", "y"])  # no phrase; *1F as C; the paper
    assert accept_main([str(run_dir)], ask=lambda _: next(answers)) == 0
    saved = {s.trait_id: s for s in load_seeds(path)}["caffeine_metabolism"]
    assert saved.phenotype_terms == caffeine.phenotype_terms
    assert saved.allele_aliases["rs762551"]["*1F"] == "C"
    assert saved.pmids[-1] == "39613205"


def test_a_new_seed_is_added_and_the_env_path_is_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "seeds.json"
    monkeypatch.setenv("WHOAMI_SEEDS_PATH", str(path))
    assert seeds_path() == path
    save_seed(
        Seed(trait_id="eye_colour", name="Eye Colour", category="appearance"), path
    )
    [saved] = load_seeds(path)
    assert saved.name == "Eye Colour"


def test_cli_research_and_resume_read_the_seeds_path_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import datetime, timezone
    from typing import Any

    from backend.services.research import __main__ as cli
    from backend.services.research.types import RunRecord

    seeds_file = tmp_path / "other-seeds.json"
    monkeypatch.setenv("WHOAMI_SEEDS_PATH", str(seeds_file))
    calls: list[dict[str, Any]] = []
    record = RunRecord(
        run_id="r",
        trait_id="t",
        trait_name="T",
        started_at=datetime(2026, 11, 17, tzinfo=timezone.utc),
    )

    def fake(*args: Any, **kwargs: Any) -> RunRecord:
        calls.append(kwargs)
        return record

    monkeypatch.setattr(cli, "research", fake)
    monkeypatch.setattr(cli, "resume", fake)
    cli.main(["Trait", "--no-llm"])
    cli.main(["resume", str(tmp_path)])
    assert [call["seeds_path"] for call in calls] == [seeds_file, seeds_file]


def test_an_effect_brings_its_marker_and_paper_and_is_applied_whole() -> None:
    from backend.services.research.types import Effect

    from . import fakes

    effect = Effect(
        rsid="rs762551",
        allele="A",
        results=fakes.results("Slow", "Slow", "Fast"),
        pmid="16522833",
    )
    seed = Seed(trait_id="t", name="T", category="nutrition", effect=effect)
    assert seed.rsids == [] and seed.pmids == [], "stored lists stay as written"
    assert seed.marker_rsids == ["rs762551"] and seed.paper_pmids == ["16522833"]
    again = Seed.model_validate(seed.model_dump())
    assert again == seed, "reading a saved seed changes nothing"
    no_paper = effect.model_copy(update={"pmid": None})
    assert (
        Seed(trait_id="t", name="T", category="nutrition", effect=no_paper).paper_pmids
        == []
    ), "the PMID is optional"

    offered = Suggestion(
        kind="effect", value="rs671 A", rsid="rs671", letter="A", pmid="2562960"
    )
    bare = Seed(trait_id="t", name="T", category="health", rsids=["rs671"])
    with pytest.raises(ValueError, match="enter a result for each genotype"):
        apply_suggestions(bare, [offered])
    accepted = offered.model_copy(update={"results": fakes.results()})
    applied = apply_suggestions(bare, [accepted])
    assert applied.effect is not None
    assert (applied.effect.rsid, applied.effect.allele) == ("rs671", "A")
    assert applied.effect.results is not None
    assert applied.effect.results.reading == "dominant"
    assert applied.effect.means is None and applied.effect.inheritance is None
    assert applied.paper_pmids == ["2562960"], "the paper is always fetched"


def test_an_old_effect_with_means_still_loads() -> None:
    """Saved run inputs (2026-11-17) carry ``means`` and ``inheritance``."""
    from backend.services.research.types import Effect

    effect = Effect.model_validate(
        {
            "rsid": "rs762551",
            "allele": "A",
            "means": "break down caffeine quickly",
            "inheritance": "recessive",
            "pmid": "16522833",
        }
    )
    assert effect.results is None and effect.inheritance == "recessive"


def test_a_headline_has_no_digits() -> None:
    from backend.services.research.types import Result

    with pytest.raises(ValueError, match="no digits"):
        Result(label="Slow", headline="You have 2 copies")
    assert Result(label="Slow", headline="You  have two").headline == "You have two"


def test_the_saved_run_inputs_still_load() -> None:
    """Every run saved on this machine still loads after a change of the run
    format (the runs are not in git, so a fresh checkout has none)."""
    from backend.services.research.run import INPUTS_FILE, RUNS_DIR
    from backend.services.research.types import RunInputs, RunRecord

    folders = sorted(path.parent for path in RUNS_DIR.glob("*/run.json"))
    if not folders:
        pytest.skip("no saved runs on this machine")
    for folder in folders:
        inputs = folder / INPUTS_FILE
        if inputs.is_file():
            RunInputs.model_validate_json(inputs.read_text(encoding="utf-8"))
        RunRecord.model_validate_json((folder / "run.json").read_text("utf-8"))


def test_the_seed_file_declares_effects_except_for_educational_traits() -> None:
    seeds = load_seeds(SEEDS_PATH)
    assert {seed.trait_id for seed in seeds if seed.effect is None} == {
        "photic_sneeze_reflex"
    }, "photic sneezing intentionally derives no personal genotype outcome"
    for seed in seeds:
        if seed.effect is None:
            continue
        assert seed.effect.rsid in seed.rsids and seed.effect.pmid in seed.pmids
        assert seed.effect.results is not None, seed.trait_id
        assert seed.effect.means is None and seed.effect.inheritance is None


def test_seeds_and_drafts_are_written_with_lf_line_endings(tmp_path: Path) -> None:
    from backend.services.curator import write_entry
    from backend.services.research.templates import draft_entry

    from . import fakes

    path = tmp_path / "seeds.json"
    save_seed(Seed(trait_id="t", name="T", category="health"), path)
    entry = draft_entry(
        fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        fakes.sources(),
        fakes.findings(),
        provenance=fakes.provenance(),
    )
    write_entry(tmp_path / "entry.json", entry)
    for written in (path, tmp_path / "entry.json"):
        assert b"\r\n" not in written.read_bytes(), written.name
