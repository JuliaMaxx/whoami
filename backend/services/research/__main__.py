"""``python -m backend.services.research "Trait name"``: run the pipeline once."""

import argparse
import sys

from .llm import LLMClient, LLMConfig
from .run import research


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.research",
        description="Draft a trait entry from its name; the draft lands in "
        "curation/drafts/ and the run record in curation/runs/.",
    )
    parser.add_argument("trait", help='for example "Lactose digestion ability"')
    parser.add_argument("--no-llm", action="store_true", help="template drafter only")
    parser.add_argument("--limit", type=int, default=10, help="papers per search")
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
