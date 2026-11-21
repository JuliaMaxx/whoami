"""``python -m backend.services.research "Trait name"``: run the pipeline once.

``python -m backend.services.research replay curation/runs/<run_id>``: verify
the saved responses of a run and replay its non-model steps offline.

``python -m backend.services.research resume curation/runs/<run_id>``: run the
trait again from those saved responses with the model; every model call the
run finished comes from the reply cache in ``curation/cache/llm/``.

``python -m backend.services.research discover "Trait name"``: search and print
seed suggestions with their sentences; ``accept curation/runs/<run_id>`` asks
y/n for each and saves the accepted ones into the seed."""

import argparse
import dataclasses
import sys
from collections.abc import Callable
from pathlib import Path

from .llm import LLMClient, LLMConfig
from .replay import ReplayError, replay, resume
from .run import INPUTS_FILE, LLM_CACHE_DIR, research
from .seeds import apply_suggestions, load_seeds, save_seed, seed_for, seeds_path
from .types import Results, RunInputs, RunRecord, Suggestion

MAX_LIMIT = 20  # the same cap as the curator API
COPY_WORDS = {
    "no_copies": "no copies",
    "one_copy": "one copy",
    "two_copies": "two copies",
}


def limit_type(value: str) -> int:
    number = int(value)
    if not 1 <= number <= MAX_LIMIT:
        raise argparse.ArgumentTypeError(f"must be between 1 and {MAX_LIMIT}")
    return number


def replay_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.research replay",
        description="Verify the SHA-256 of every saved response of a run, then "
        "replay acquisition, resolution, findings, the template drafter and the "
        "checks offline and compare the draft.",
    )
    parser.add_argument("run_dir", type=Path, help="curation/runs/<run_id>")
    args = parser.parse_args(argv)
    try:
        result = replay(args.run_dir)
    except ReplayError as error:
        print(f"replay refused: {error}", file=sys.stderr)
        return 1
    print(
        f"replay of {result.run_id}: {result.verified_responses} responses verified, "
        f"identical={result.identical}"
    )
    for note in result.notes:
        print(f"  note: {note}")
    for difference in result.differences:
        print(f"  differs: {difference}")
    if result.error:
        print(f"  error: {result.error}", file=sys.stderr)
    return 0 if result.identical is not False and not result.error else 1


def model_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--overwrite", action="store_true", help="replace the draft")
    parser.add_argument(
        "--base-url", help="model endpoint (Ollama: http://127.0.0.1:11434/v1)"
    )
    parser.add_argument("--model", help="model name at the endpoint")
    parser.add_argument(
        "--num-ctx", type=int, help="Ollama context window per call (default 16384)"
    )
    parser.add_argument(
        "--deadline",
        type=float,
        metavar="SECONDS",
        help="skip model steps once the run is older (default: no deadline)",
    )
    parser.add_argument(
        "--no-cache", action="store_true", help="ask the model again, do not reuse"
    )


def client(args: argparse.Namespace) -> LLMClient:
    config = LLMConfig.from_env()
    changes: dict[str, object] = {}
    if args.base_url:
        changes["base_url"] = args.base_url.rstrip("/")
    if args.model:
        changes["model"] = args.model
    if args.num_ctx:
        changes["num_ctx"] = args.num_ctx
    return LLMClient(dataclasses.replace(config, **changes))  # type: ignore[arg-type]


def resume_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.research resume",
        description="Run the trait of a saved run again from its saved responses "
        "with the model; finished model calls come from the reply cache.",
    )
    parser.add_argument("run_dir", type=Path, help="curation/runs/<run_id>")
    model_options(parser)
    args = parser.parse_args(argv)
    try:
        record = resume(
            args.run_dir,
            seeds_path=seeds_path(),
            llm=client(args),
            llm_cache_dir=None if args.no_cache else LLM_CACHE_DIR,
            overwrite=args.overwrite,
            deadline_seconds=args.deadline,
        )
    except ReplayError as error:
        print(f"resume refused: {error}", file=sys.stderr)
        return 1
    return report(record)


def discover_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.research discover",
        description="Search for a trait and print seed suggestions with the "
        "sentences behind them; no model, no draft, the seeds file is unchanged.",
    )
    parser.add_argument("trait", help="a trait name or the id of a saved seed")
    parser.add_argument(
        "--also-known-as", action="append", default=[], help="another name (repeat)"
    )
    parser.add_argument("--rsid", action="append", default=[], help="a known marker")
    parser.add_argument(
        "--limit", type=limit_type, default=20, help="papers per search (1-20)"
    )
    args = parser.parse_args(argv)
    seed, _ = seed_for(args.trait, load_seeds(seeds_path()))
    seed = seed.model_copy(
        update={
            "synonyms": list(dict.fromkeys([*seed.synonyms, *args.also_known_as])),
            "rsids": list(dict.fromkeys([*seed.rsids, *args.rsid])),
        }
    )
    record = research(
        seed.name, seed=seed, use_llm=False, limit=args.limit, discover=True
    )
    print(f"run {record.run_id}: {len(record.suggestions)} suggestion(s)")
    for number, suggestion in enumerate(record.suggestions, 1):
        print_suggestion(number, suggestion)
    print(
        "accept them with: python -m backend.services.research accept "
        f"curation/runs/{record.run_id}"
    )
    return 1 if record.error else 0


def print_suggestion(number: int, suggestion: Suggestion) -> None:
    letter = f" letter={suggestion.letter}" if suggestion.letter else ""
    marker = f" for {suggestion.rsid}" if suggestion.rsid else ""
    print(f"{number:3}. [{suggestion.kind}] {suggestion.value}{marker}{letter}")
    for line in (suggestion.question, suggestion.note):
        if line:
            print(f"       {line}")
    for evidence in suggestion.evidence:
        print(f'       "{evidence.sentence}" ({evidence.title})')


def accept_main(argv: list[str], ask: Callable[[str], str] = input) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.research accept",
        description="Go through the suggestions of a run, answer y/n to each "
        "and save the accepted ones into the trait's seed.",
    )
    parser.add_argument("run_dir", type=Path, help="curation/runs/<run_id>")
    args = parser.parse_args(argv)
    try:
        record = RunRecord.model_validate_json(
            (args.run_dir / "run.json").read_text(encoding="utf-8")
        )
        inputs = RunInputs.model_validate_json(
            (args.run_dir / INPUTS_FILE).read_text(encoding="utf-8")
        )
    except (OSError, ValueError) as error:
        print(f"accept refused: {error}", file=sys.stderr)
        return 1
    path = seeds_path()
    saved = {s.trait_id: s for s in load_seeds(path)}
    seed = saved.get(record.trait_id, inputs.seed)
    accepted: list[Suggestion] = []
    for number, suggestion in enumerate(record.suggestions, 1):
        print_suggestion(number, suggestion)
        if ask("       accept? [y/N] ").strip().lower() != "y":
            continue
        if suggestion.kind == "allele_alias":
            offered = suggestion.letter or ""
            letter = ask(f"       letter (A/C/G/T) [{offered}] ").strip().upper()
            letter = letter or offered
            if letter not in ("A", "C", "G", "T"):
                print("       skipped: no letter chosen")
                continue
            suggestion = suggestion.model_copy(update={"letter": letter})
        if suggestion.kind == "effect":
            letter = suggestion.letter or "?"
            labels = {
                key: ask(f"       result for {words} of {letter} (e.g. Fast) ").strip()
                for key, words in COPY_WORDS.items()
            }
            pmid = ask(f"       PMID, optional [{suggestion.pmid or ''}] ").strip()
            pmid = pmid or suggestion.pmid or ""
            try:
                results = Results.model_validate(
                    {key: {"label": label} for key, label in labels.items()}
                )
            except ValueError as error:
                print(f"       skipped: {error}")
                continue
            if pmid and not pmid.isdigit():
                print("       skipped: a PMID is digits only")
                continue
            suggestion = suggestion.model_copy(
                update={"results": results, "pmid": pmid or None}
            )
        accepted.append(suggestion)
    if not accepted:
        print("nothing accepted; the seeds file is unchanged")
        return 0
    try:
        save_seed(apply_suggestions(seed, accepted), path)
    except ValueError as error:  # pydantic's ValidationError is a ValueError
        print(f"nothing saved: {error}", file=sys.stderr)
        return 1
    print(f"saved {len(accepted)} suggestion(s) into the seed of {seed.name} ({path})")
    print(
        "draft it with: python -m backend.services.research "
        f"{seed.trait_id} --overwrite"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["replay"]:
        return replay_main(argv[1:])
    if argv[:1] == ["resume"]:
        return resume_main(argv[1:])
    if argv[:1] == ["discover"]:
        return discover_main(argv[1:])
    if argv[:1] == ["accept"]:
        return accept_main(argv[1:])
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.research",
        description="Draft a trait entry from its name; the draft lands in "
        "curation/drafts/ and the run record in curation/runs/.",
    )
    parser.add_argument("trait", help='for example "Lactose digestion ability"')
    parser.add_argument("--no-llm", action="store_true", help="template drafter only")
    parser.add_argument(
        "--limit", type=limit_type, default=20, help="papers per search (1-20)"
    )
    model_options(parser)
    args = parser.parse_args(argv)

    record = research(
        args.trait,
        seeds_path=seeds_path(),
        llm=None if args.no_llm else client(args),
        use_llm=not args.no_llm,
        limit=args.limit,
        overwrite=args.overwrite,
        deadline_seconds=args.deadline,
        llm_cache_dir=None if args.no_cache else LLM_CACHE_DIR,
    )
    return report(record)


def report(record: RunRecord) -> int:
    print(f"run {record.run_id}: {record.seconds} s, drafter={record.drafter}")
    for step in record.steps:
        line = f"  {step.status:6} {step.seconds:7.2f} s  {step.name}"
        print(line + (f"  ({step.detail})" if step.detail else ""))
    for check in record.checks:
        print(f"  check {check.level}: {check.name}: {check.message}")
    for warning in record.warnings:
        print(f"  warning: {warning}")
    if record.error:
        print(f"  error: {record.error}", file=sys.stderr)
        return 1
    print(f"  draft: {record.draft_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
