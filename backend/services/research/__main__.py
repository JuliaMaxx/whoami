"""``python -m backend.services.research "Trait name"``: run the pipeline once.

``python -m backend.services.research replay curation/runs/<run_id>``: verify
the saved responses of a run and replay its non-model steps offline.

``python -m backend.services.research resume curation/runs/<run_id>``: run the
trait again from those saved responses with the model; every model call the
run finished comes from the reply cache in ``curation/cache/llm/``."""

import argparse
import dataclasses
import sys
from pathlib import Path

from .llm import LLMClient, LLMConfig
from .replay import ReplayError, replay, resume
from .run import LLM_CACHE_DIR, research
from .types import RunRecord

MAX_LIMIT = 20  # the same cap as the curator API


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
        "--num-ctx", type=int, help="Ollama context window per call (default 8192)"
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
            llm=client(args),
            llm_cache_dir=None if args.no_cache else LLM_CACHE_DIR,
            overwrite=args.overwrite,
            deadline_seconds=args.deadline,
        )
    except ReplayError as error:
        print(f"resume refused: {error}", file=sys.stderr)
        return 1
    return report(record)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["replay"]:
        return replay_main(argv[1:])
    if argv[:1] == ["resume"]:
        return resume_main(argv[1:])
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.research",
        description="Draft a trait entry from its name; the draft lands in "
        "curation/drafts/ and the run record in curation/runs/.",
    )
    parser.add_argument("trait", help='for example "Lactose digestion ability"')
    parser.add_argument("--no-llm", action="store_true", help="template drafter only")
    parser.add_argument(
        "--limit", type=limit_type, default=10, help="papers per search (1-20)"
    )
    model_options(parser)
    args = parser.parse_args(argv)

    record = research(
        args.trait,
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
