"""A report built from a small fictional experiment folder, and the CLI around it."""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend.models.trait import TraitEntry, approve
from backend.services.experiment.__main__ import main
from backend.services.experiment.report import Report, build_report, render_markdown

ROOT = Path(__file__).resolve().parents[4]
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"
FIXTURES = ROOT / "backend/tests/fixtures/experiment"
RUN_ID = "alcohol_flush-20261114T120000Z"
NOW = datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc)
FIXTURE = "backend/tests/dna_samples/23andme/sample_traits.txt"


def write(path: Path, entry: TraitEntry) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(entry.model_dump(mode="json"), indent=2)
    path.write_text(payload, encoding="utf-8")


def strand_flipped(data: dict[str, Any]) -> None:
    """The classic pipeline mistake: rs671 reported as C/T, the reverse strand."""
    complement = {"A": "T", "G": "C"}
    marker = data["markers"][0]
    marker["alleles"] = [complement[allele] for allele in marker["alleles"]]
    for meaning in marker["genotype_meanings"]:
        meaning["genotype"] = "".join(
            sorted(complement[c] for c in meaning["genotype"])
        )
    for rule in data["interpretation"]["rules"]:
        rule["genotype"] = "".join(sorted(complement[c] for c in rule["genotype"]))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A project root with one trait in both catalogs, its run and its first pass."""
    manual = TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))
    write(tmp_path / "data/catalog/manual/alcohol_flush.json", manual)
    data = manual.model_dump(mode="json")
    strand_flipped(data)
    data["provenance"] = {
        "method": "pipeline",
        "run_id": RUN_ID,
        "generator": "whoami-research/2",
        "drafted_at": "2026-11-14T12:00:12Z",
    }
    data["review"] = {"status": "draft"}
    outcome = data["interpretation"]["outcomes"]["one_copy"]
    outcome["headline"] = "You are likely to flush after alcohol, by ALDH2 genotype."
    reviewed = TraitEntry.model_validate(data)
    pipeline = tmp_path / "data/catalog/pipeline/alcohol_flush.json"
    write(pipeline, approve(reviewed, "tester", NOW))
    # The first pass: the same entry before review, with a finding the curator
    # rejected and the headline as the pipeline wrote it.
    data["evidence"]["findings"].append(
        {
            "id": "f5",
            "source_id": "cho_2023",
            "statement": "Fictional: flushing was reported by every participant.",
            "locator": "Discussion, paragraph 9",
            "support": "supports",
            "rsid": "rs671",
            "allele": "T",
        }
    )
    outcome["headline"] = "You will flush."
    run_dir = tmp_path / "curation/runs" / RUN_ID
    write(run_dir / "draft.json", TraitEntry.model_validate(data))
    shutil.copy(FIXTURES / "run.json", run_dir / "run.json")
    shutil.copy(FIXTURES / "effort.csv", tmp_path / "curation/effort.csv")
    shutil.copy(FIXTURES / "readability.csv", tmp_path / "curation/readability.csv")
    sample = tmp_path / FIXTURE
    sample.parent.mkdir(parents=True)
    shutil.copy(FIXTURES / "23andme_traits.txt", sample)
    return tmp_path


@pytest.mark.parametrize("layout", ["curation", "thesis"])
def test_report_tabulates_every_measure(root: Path, layout: str) -> None:
    if layout == "thesis":
        (root / "thesis").mkdir()
        for name in ("effort.csv", "readability.csv"):
            shutil.move(root / "curation" / name, root / "thesis" / name)
    report = build_report(root)
    assert report.problems == []
    assert [(e.trait_id, e.method, e.total) for e in report.effort] == [
        ("alcohol_flush", "manual", 115.0),
        ("alcohol_flush", "pipeline", 30.0),
    ]
    assert report.effort[0].minutes == {
        "research": 40.0,
        "drafting": 55.0,
        "review": 20.0,
        "approval": 0.0,
    }
    assert [(t.method, t.traits, t.total) for t in report.effort_totals] == [
        ("manual", 1, 115.0),
        ("pipeline", 1, 30.0),
    ]
    assert [
        (r.method, r.ratings, r.mean_score, r.all_blind) for r in report.readability
    ] == [("manual", 2, 4.5, True), ("pipeline", 2, 2.5, True)]
    [run] = report.runs
    assert (run.run_id, run.trait_id, run.drafter) == (
        RUN_ID,
        "alcohol_flush",
        "template",
    )
    assert (run.seconds, run.check_errors, run.check_warnings) == (12.5, 1, 2)
    assert (run.warnings, run.error) == (1, None)
    [diff] = report.diffs
    assert (diff.trait_id, diff.method) == ("alcohol_flush", "pipeline")
    assert diff.first_pass == f"curation/runs/{RUN_ID}/draft.json"
    assert (diff.diff.texts.changed, diff.diff.texts.removed) == (1, 2)
    assert (diff.diff.facts.changed, diff.diff.facts.removed) == (0, 4)
    assert diff.diff.findings_rejected == ["f5"] and diff.diff.alleles_changed == []
    assert (diff.diff.citations.findings, diff.diff.citations.accurate) == (5, 4)
    [row] = report.agreement
    assert row.fixture == FIXTURE and row.trait_id == "alcohol_flush"
    assert (row.manual_outcome, row.pipeline_outcome) == ("one_copy", "unavailable")
    assert (row.manual_result, row.pipeline_result) == ("likely", "unavailable")
    assert (row.manual_primary, row.pipeline_primary) == (
        "rs671 found AG",
        "rs671 unsupported",
    )
    assert row.agree is False
    assert row.manual_markers == {"rs671": "found AG"}
    assert row.pipeline_markers == {"rs671": "unsupported"}

    markdown = render_markdown(report)
    assert markdown.startswith("# Thesis experiment report\n")
    assert "| alcohol_flush | manual | 40 | 55 | 20 | 0 | 115 |" in markdown
    assert "| alcohol_flush | pipeline | 0 | 0 | 25 | 5 | 30 |" in markdown
    assert "| manual | 1 | 40 | 55 | 20 | 0 | 115 |" in markdown
    assert "| pipeline | 1 | 0 | 0 | 25 | 5 | 30 |" in markdown
    assert "| alcohol_flush | manual | 2 | 4.5 | yes |" in markdown
    assert "| alcohol_flush | pipeline | 2 | 2.5 | yes |" in markdown
    assert (
        f"| {RUN_ID} | alcohol_flush | template | 12.5 | 1 | 2 | 1 | no |" in markdown
    )
    assert (
        f"| alcohol_flush | pipeline | curation/runs/{RUN_ID}/draft.json "
        "| 1 | 0 | 2 | " in markdown
    )
    assert "| 0 | 0 | 4 | " in markdown
    assert (
        "| 1 (f5) | 0 | 4 of 5 (80%) | 0 | 17 of 17 -> 17 of 17 "
        "| rs671 changed: studied C/T -> C/T, effect A/T -> A | 0 |"
    ) in markdown
    assert (
        f"| {FIXTURE} | alcohol_flush | one_copy | unavailable | likely "
        "| unavailable | rs671 found AG | rs671 unsupported | no | "
        "manual: rs671 found AG; pipeline: rs671 unsupported |"
    ) in markdown
    assert "## Problems" not in markdown


def test_the_working_draft_is_the_fallback_first_pass(root: Path) -> None:
    run_dir = root / "curation/runs" / RUN_ID
    drafts = root / "curation/drafts"
    drafts.mkdir()
    shutil.move(str(run_dir / "draft.json"), str(drafts / "alcohol_flush.json"))
    [diff] = build_report(root).diffs
    assert diff.first_pass == "curation/drafts/alcohol_flush.json"
    assert diff.diff.findings_rejected == ["f5"]


@pytest.mark.parametrize("layout", ["curation", "thesis"])
def test_the_manual_first_pass_is_diffed_too(root: Path, layout: str) -> None:
    data = json.loads(MANUAL.read_text(encoding="utf-8"))
    data["texts"]["simple_summary"] = "Fictional first wording."
    first_pass = root / layout / "first-pass/manual/alcohol_flush.json"
    write(first_pass, TraitEntry.model_validate(data))
    report = build_report(root)
    assert [(d.trait_id, d.method, d.first_pass) for d in report.diffs] == [
        ("alcohol_flush", "manual", f"{layout}/first-pass/manual/alcohol_flush.json"),
        ("alcohol_flush", "pipeline", f"curation/runs/{RUN_ID}/draft.json"),
    ]
    manual = report.diffs[0].diff
    assert [(c.change, c.path) for c in manual.changes] == [
        ("changed", "texts.simple_summary")
    ]
    assert manual.citations.accurate == manual.citations.findings == 4
    markdown = render_markdown(report)
    assert (
        f"| alcohol_flush | manual | {layout}/first-pass/manual/alcohol_flush.json "
        "| 1 | 0 | 0 | " in markdown
    )


def test_pipeline_snapshot_survives_without_local_run_folders(root: Path) -> None:
    original = root / "curation/runs" / RUN_ID / "draft.json"
    snapshot = root / "thesis/first-pass/pipeline/alcohol_flush.json"
    snapshot.parent.mkdir(parents=True)
    shutil.copy2(original, snapshot)
    shutil.rmtree(root / "curation/runs")
    report = build_report(root)
    assert [(d.method, d.first_pass) for d in report.diffs] == [
        ("pipeline", "thesis/first-pass/pipeline/alcohol_flush.json")
    ]


def renamed(data: dict[str, Any], names: dict[str, str]) -> None:
    """Rename outcome keys the way an independent author would."""
    interpretation = data["interpretation"]
    interpretation["outcomes"] = {
        names.get(key, key): value for key, value in interpretation["outcomes"].items()
    }
    for rule in interpretation["rules"]:
        rule["outcome"] = names.get(rule["outcome"], rule["outcome"])
    for meaning in data["markers"][0]["genotype_meanings"]:
        if meaning.get("outcome"):
            meaning["outcome"] = names.get(meaning["outcome"], meaning["outcome"])


def test_agreement_compares_meaning_not_outcome_keys(root: Path) -> None:
    data = json.loads(MANUAL.read_text(encoding="utf-8"))
    renamed(data, {"one_copy": "carrier", "two_copies": "double", "no_copies": "none"})
    data["provenance"] = {"method": "pipeline", "run_id": RUN_ID}
    pipeline = root / "data/catalog/pipeline/alcohol_flush.json"
    write(pipeline, approve(TraitEntry.model_validate(data), "tester", NOW))
    [row] = build_report(root).agreement
    assert (row.manual_outcome, row.pipeline_outcome) == ("one_copy", "carrier")
    assert row.manual_result == row.pipeline_result == "likely"
    assert row.manual_primary == row.pipeline_primary == "rs671 found AG"
    assert row.agree is True and row.manual_markers == row.pipeline_markers == {}
    # Same key names, opposite meaning: the pipeline entry calls AG less likely.
    data = json.loads(MANUAL.read_text(encoding="utf-8"))
    data["interpretation"]["outcomes"]["one_copy"]["tone"] = "less_likely"
    data["provenance"] = {"method": "pipeline", "run_id": RUN_ID}
    write(pipeline, approve(TraitEntry.model_validate(data), "tester", NOW))
    [row] = build_report(root).agreement
    assert row.manual_outcome == row.pipeline_outcome == "one_copy"
    assert (row.manual_result, row.pipeline_result) == ("likely", "less_likely")
    assert row.agree is False
    assert row.manual_markers == row.pipeline_markers == {"rs671": "found AG"}


def test_unknown_readability_slots_are_problems(root: Path) -> None:
    ratings = root / "curation/readability.csv"
    with ratings.open("a", encoding="utf-8") as handle:
        handle.write(
            "alcohol_flush,manual,texts.layers.simple[0].body,1,yes,rater-a,\n"
            "alcohol_flush,pipeline,outcomes[carrier].headline,1,yes,rater-a,\n"
            "lactose,manual,texts.simple_summary,1,yes,rater-a,\n"
            "alcohol_flush,manual,"
            "texts.layers.simple[What the trait actually describes].body,"
            "3,no,rater-a,\n"
        )
    report = build_report(root)
    assert report.problems == [
        "readability.csv line 6: unknown slot 'texts.layers.simple[0].body' "
        "for the manual entry 'alcohol_flush'",
        "readability.csv line 7: unknown slot 'outcomes[carrier].headline' "
        "for the pipeline entry 'alcohol_flush'",
        "readability.csv line 8: no approved manual entry 'lactose'",
    ]
    assert [
        (r.method, r.ratings, r.mean_score, r.all_blind) for r in report.readability
    ] == [("manual", 3, 4.0, False), ("pipeline", 2, 2.5, True)]


def test_missing_inputs_give_empty_tables(tmp_path: Path) -> None:
    report = build_report(tmp_path)
    assert report == Report(
        effort=[],
        effort_totals=[],
        readability=[],
        runs=[],
        diffs=[],
        agreement=[],
        problems=[],
    )
    markdown = render_markdown(report)
    assert markdown.count("\n## ") == 6
    separators = [line for line in markdown.splitlines() if line.startswith("| --- |")]
    assert len(separators) == 6 and "## Problems" not in markdown


def test_malformed_rows_are_reported_not_raised(tmp_path: Path) -> None:
    curation = tmp_path / "curation"
    curation.mkdir()
    (curation / "effort.csv").write_text(
        "trait_id,method,phase,active_minutes,date,run_id,notes\n"
        "lactose,Manual,research,30,2026-11-20,,\n"
        "lactose,by hand,review,ten,,,\n"
        "\n",
        encoding="utf-8",
    )
    (curation / "readability.csv").write_text(
        "trait_id,method,slot\nlactose,manual,texts.description\n", encoding="utf-8"
    )
    broken = curation / "runs" / "broken"
    broken.mkdir(parents=True)
    (broken / "run.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "data/catalog/pipeline").mkdir(parents=True)
    (tmp_path / "data/catalog/pipeline/lactose.json").write_text("{}", encoding="utf-8")
    report = build_report(tmp_path)
    assert [(e.trait_id, e.method, e.total) for e in report.effort] == [
        ("lactose", "manual", 30.0)
    ]
    assert report.readability == [] and report.runs == [] and report.diffs == []
    assert len(report.problems) == 4
    assert report.problems[0].startswith("effort.csv line 3: method:")
    assert "active_minutes:" in report.problems[0]
    assert report.problems[1].startswith("readability.csv: missing columns")
    assert report.problems[2].startswith("curation/runs/broken/run.json:")
    assert report.problems[3].startswith("pipeline catalog: lactose.json skipped")
    markdown = render_markdown(report)
    assert "## Problems" in markdown and "- effort.csv line 3" in markdown


def test_cli_report_prints_and_writes_markdown(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = root / "curation" / "report.md"
    assert main(["report", "--root", str(root), "--out", str(out)]) == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("# Thesis experiment report\n")
    assert "| alcohol_flush | manual | 40 | 55 | 20 | 0 | 115 |" in captured.out
    assert out.read_text(encoding="utf-8") == captured.out
    assert "written to" in captured.err


def test_cli_diff_prints_counts_and_paths(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = root / "curation/runs" / RUN_ID / "draft.json"
    approved = root / "data/catalog/pipeline/alcohol_flush.json"
    assert main(["diff", str(draft), str(approved)]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("alcohol_flush: first pass versus approved entry\n")
    assert "  text slots: 1 changed, 0 added, 2 removed, " in printed
    assert "  facts: 0 changed, 0 added, 4 removed, " in printed
    assert "  findings rejected: f5\n" in printed
    assert "  alleles changed: none\n" in printed
    assert "  citations: 4 of 5 (80%)\n  citations corrected: none\n" in printed
    assert "  paragraphs citing a finding: 17 of 17 -> 17 of 17\n" in printed
    assert "  alleles rs671 changed: studied C/T -> C/T, effect A/T -> A\n" in printed
    assert "  changed text outcomes[one_copy].headline\n" in printed
    assert "    - You will flush.\n" in printed
    assert (
        "    + You are likely to flush after alcohol, by ALDH2 genotype.\n" in printed
    )
    assert "  removed fact findings[f5].allele\n    - T\n" in printed
    assert main(["diff", str(draft), str(approved), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["findings_rejected"] == ["f5"] and data["texts"]["changed"] == 1
    assert data["changes"][0]["path"] == "outcomes[one_copy].headline"
    assert main(["diff", str(draft), str(root / "missing.json")]) == 1
    assert capsys.readouterr().err.startswith("error:")
