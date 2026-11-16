# Prompts of the research pipeline

The version-controlled prompts for the two steps of `backend/services/research`
that a language model may help with: reading findings out of papers
(`findings.llm_findings`) and drafting the entry texts (`draft.draft_entry`).
The deterministic steps never use them, and the template drafter
(`templates.draft_entry`) needs neither a model nor a prompt.

## Files

| File | Used by | Content |
| --- | --- | --- |
| `draft-entry.system.md` | `draft.draft_entry` | the role, the six rules every draft must satisfy, the length targets, the voice |
| `draft-entry.user.md` | `draft.draft_entry` | the user message template; its `{{placeholders}}` are filled from the seed, the resolved markers with their studied alleles and the three genotypes to cover, the plan, the sources of the cited findings, the findings the public texts may cite (`templates.public_findings`) as compact JSON, short excerpts of their papers and the schema |
| `draft-entry.schema.json` | `draft.draft_entry` | `DraftContent.model_json_schema()` from `types.py`; sent without its titles, in the prompt and as Ollama's `format`; a test keeps it in sync |
| `findings.*.md` | `findings.llm_findings` | reading findings with verbatim quotes out of abstracts and full text |

## Prompt version

`draft.prompt_version(prompts_dir)` hashes every file in this folder (name and
bytes, in sorted order) into a 12-character id. Every run records it in
`run.json` (`llm.prompt_version`) and every model-drafted entry carries it in
`provenance.prompt_version`, so a draft can always be traced to the exact prompt
wording that produced it. Editing any file here, this README included, changes
the version; template-drafted entries carry `null` because no prompt was used.

Regenerate the schema after a change to `DraftContent` (from the project root):

```powershell
python -c "import json; from backend.services.research.types import DraftContent; open('curation/prompts/draft-entry.schema.json', 'w', encoding='utf-8').write(json.dumps(DraftContent.model_json_schema(), indent=2, ensure_ascii=False) + '\n')"
```

## Running with a model

The default is a local Ollama server, called on its native `/api/chat` with
the reply's JSON schema as `format` (the server keeps the reply to that shape),
`num_ctx` and `num_predict` per call, and streaming. Any other server is called
as an OpenAI-compatible `/chat/completions` endpoint in JSON mode, also
streamed.

```powershell
ollama pull llama3.1:8b
ollama serve                      # http://127.0.0.1:11434
python -m backend.services.research "Lactose digestion ability"
```

Another endpoint or model is configured with environment variables (or with the
`--base-url` and `--model` options of the command):

| Variable | Default | Meaning |
| --- | --- | --- |
| `WHOAMI_LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | the endpoint; a URL with port 11434 is Ollama (`/api/chat`), any other gets `/chat/completions` appended |
| `WHOAMI_LLM_API` | from the URL | `ollama` or `openai`, when the port does not tell |
| `WHOAMI_LLM_MODEL` | `llama3.1:8b` | model name at that endpoint |
| `WHOAMI_LLM_API_KEY` | none | sent as a Bearer token when set |
| `WHOAMI_LLM_FIRST_TOKEN_TIMEOUT` | `1800` | seconds for the first output of a call: loading the model and reading the prompt, which Ollama does before it sends anything |
| `WHOAMI_LLM_TIMEOUT` | `300` | idle timeout: seconds between two pieces of output; a slow model that keeps writing is never cut off |
| `WHOAMI_LLM_NUM_CTX` | `8192` | Ollama's context window per call (`--num-ctx`) |

When no endpoint answers, the run says so in its warnings and uses the template
drafter; `--no-llm` skips the model on purpose. Reading one paper sends about
1.5k tokens and a draft call about 3k plus the reply, so 8192 is enough; every
call's prompt and reply tokens and tokens per second are in `run.json`
(`llm.exchanges`), and a prompt that fills 90 % of `num_ctx`, or leaves less
than the reply's token budget, is a warning. A
smaller `num_ctx` (or model) that fits entirely on the GPU is much faster than
one that spills to the CPU: check `ollama ps`.

Every reply is cached under `curation/cache/llm/<sha256 of the request>.json`,
once it is accepted (a findings reply at once, a draft only after it
passes validation), so asking the same model the same thing again costs
nothing:
`python -m backend.services.research resume curation/runs/<run_id>` runs the
trait again from that run's saved responses and repeats only the model calls
that never finished (`--no-cache` asks again).

## What happens in a draft call

1. `draft-entry.user.md` is rendered with the fixed facts. The plan in it
   (primary marker, counted allele, outcome keys and tones, or educational) is
   computed by `templates.plan_entry`, the same function the template drafter
   uses, so both drafters agree on the decision table.
2. The reply must be one JSON object; the `_meta` key the client adds is dropped
   and the rest is validated as `DraftContent`.
3. A reply that names a marker outside the resolved ones (in
   `genotype_meanings`, `marker_summaries`, `marker_finding_ids` or
   `primary_marker`) or cites a finding id that does not exist is rejected: the
   model cannot add markers, sources or evidence. A reply whose strategy,
   primary marker, rules (genotype to outcome key) or outcome tones differ from
   the plan, or that gives a context marker's genotype meaning an outcome, is
   rejected too: the model writes the words, never the table.
4. On a validation error the model is asked once more with the error text
   appended to the same user prompt. A second failure raises `DraftError`; the
   run records it and falls back to the template drafter.
5. A summary, genotype meaning or outcome whose wording breaks a check (a
   number or quantity word; an outcome that does not say "in the included
   research") is replaced by the template drafter's text for the same slot,
   with a warning, instead of failing the draft.
6. Every request and reply is written to
   `curation/runs/<run_id>/llm/<nnn>-request.json` and `<nnn>-response.json`,
   so a run can be audited and replayed.
