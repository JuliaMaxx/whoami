"""``python -m backend.services.research "Trait name"``: run the pipeline once.

``python -m backend.services.research replay curation/runs/<run_id>``: verify
the saved responses of a run and replay its non-model steps offline."""

import argparse
import sys
from pathlib import Path

from .llm import LLMClient, LLMConfig
from .replay import ReplayError, replay
from .run import research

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


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["replay"]:
        return replay_main(argv[1:])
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
    parser.add_argument("--overwrite", action="store_true", help="replace the draft")
    parser.add_argument("--base-url", help="OpenAI-compatible endpoint (Ollama /v1)")
    parser.add_argument("--model", help="model name at the endpoint")
    args = parser.parse_args(argv)

    llm = None
    if not args.no_llm:
        config = LLMConfig.from_env()
        if args.base_url:
            config = LLMConfig(
                base_url=args.base_url.rstrip("/"),
                model=args.model or config.model,
                api_key=config.api_key,
                timeout=config.timeout,
            )
        elif args.model:
            config = LLMConfig(
                base_url=config.base_url,
                model=args.model,
                api_key=config.api_key,
                timeout=config.timeout,
            )
        llm = LLMClient(config)

    record = research(
        args.trait,
        llm=llm,
        use_llm=not args.no_llm,
        limit=args.limit,
        overwrite=args.overwrite,
    )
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
