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
| `draft-entry.user.md` | `draft.draft_entry` | the user message template; its `{{placeholders}}` are filled from the seed, the resolved markers with their studied alleles and the three genotypes to cover, the plan, the sources, the findings as JSON, short paper excerpts and the schema |
| `draft-entry.schema.json` | `draft.draft_entry` | `DraftContent.model_json_schema()` from `types.py`, shown to the model; a test keeps it in sync |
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

The pipeline talks to any OpenAI-compatible chat endpoint in JSON mode. The
default is a local Ollama server:

```powershell
ollama pull llama3.1:8b
ollama serve                      # http://127.0.0.1:11434; the /v1 endpoint is used
python -m backend.services.research "Lactose digestion ability"
```

Another endpoint or model is configured with environment variables (or with the
`--base-url` and `--model` options of the command):

| Variable | Default | Meaning |
| --- | --- | --- |
| `WHOAMI_LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | base URL of an OpenAI-compatible API; `/chat/completions` is appended |
| `WHOAMI_LLM_MODEL` | `llama3.1:8b` | model name at that endpoint |
| `WHOAMI_LLM_API_KEY` | none | sent as a Bearer token when set |
| `WHOAMI_LLM_TIMEOUT` | `300` | seconds to wait for one completion |

When no endpoint answers, the run says so in its warnings and uses the template
drafter; `--no-llm` skips the model on purpose. The user prompt holds the
schema, the findings and the paper excerpts, so the model needs a context window
of at least 8k tokens (for Ollama, start the server with
`OLLAMA_CONTEXT_LENGTH=16384`).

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
5. Every request and reply is written to
   `curation/runs/<run_id>/llm/<nnn>-request.json` and `<nnn>-response.json`,
   so a run can be audited and replayed.
