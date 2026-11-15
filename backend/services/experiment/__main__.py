"""``python -m backend.services.experiment``: the ``diff`` and ``report`` commands."""

import argparse
import io
import json
import sys
from pathlib import Path

from .diff import DiffResult, diff_files
from .report import (
    allele_check,
    build_report,
    citation_accuracy,
    paragraphs_cited,
    render_markdown,
)

ROOT = Path(__file__).resolve().parents[3]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.experiment",
        description="Measure the thesis experiment: diff a first-pass draft against "
        "the approved entry, or tabulate every measure into a report.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    diff = commands.add_parser(
        "diff",
        help="count the slots that changed between a first-pass draft and the "
        "approved entry, and list them",
    )
    diff.add_argument(
        "draft",
        type=Path,
        help="the first pass, e.g. curation/runs/<run_id>/draft.json",
    )
    diff.add_argument(
        "approved",
        type=Path,
        help="the approved entry, e.g. data/catalog/pipeline/<trait_id>.json",
    )
    diff.add_argument("--json", action="store_true", help="machine-readable output")
    report = commands.add_parser(
        "report",
        help="tabulate effort, readability, pipeline runs, first-pass diffs and "
        "outcome agreement as markdown",
    )
    report.add_argument(
        "--root", type=Path, default=ROOT, help="project root (default: this checkout)"
    )
    report.add_argument("--out", type=Path, help="also write the markdown to this file")
    args = parser.parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace")  # entry texts may exceed the console
    if args.command == "diff":
        return _diff(args.draft, args.approved, args.json)
    return _report(args.root, args.out)


def _diff(draft: Path, approved: Path, as_json: bool) -> int:
    try:
        result = diff_files(draft, approved)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if as_json:
        print(json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False))
        return 0
    for line in describe(result):
        print(line)
    return 0


def describe(result: DiffResult) -> list[str]:
    """The counts, then every changed path with the text before and after."""
    lines = [f"{result.trait_id}: first pass versus approved entry"]
    for name, counts in (("text slots", result.texts), ("facts", result.facts)):
        lines.append(
            f"  {name}: {counts.changed} changed, {counts.added} added, "
            f"{counts.removed} removed, {counts.unchanged} unchanged"
        )
    lines.append(f"  findings rejected: {_listing(result.findings_rejected)}")
    lines.append(f"  findings added: {_listing(result.findings_added)}")
    lines.append(f"  citations: {citation_accuracy(result)}")
    lines.append(f"  citations corrected: {_listing(result.citations.corrected)}")
    lines.append(f"  paragraphs citing a finding: {paragraphs_cited(result)}")
    lines.append(f"  alleles changed: {_listing(result.alleles_changed)}")
    for check in result.alleles:
        lines.append(f"  alleles {allele_check(check)}")
    lines.append(f"  outcomes changed: {_listing(result.outcomes_changed)}")
    for change in result.changes:
        lines.append(f"  {change.change} {change.kind} {change.path}")
        if change.before is not None:
            lines.append(f"    - {change.before}")
        if change.after is not None:
            lines.append(f"    + {change.after}")
    return lines


def _listing(items: list[str]) -> str:
    return ", ".join(items) if items else "none"


def _report(root: Path, out: Path | None) -> int:
    markdown = render_markdown(build_report(root))
    print(markdown, end="")
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown, encoding="utf-8")
        print(f"written to {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
