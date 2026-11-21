# Prompts of the research pipeline

The version-controlled prompt of the one step of `backend/services/research`
that a language model helps with: drafting the entry's friendly texts
(`draft.draft_entry`). The model no longer reads papers for findings (the
curator declares the effect, and the sentence scan finds sentences without a
model); the 2026-11-17 runs keep the record of that step.
The deterministic steps never use them, and the template drafter
(`templates.draft_entry`) needs neither a model nor a prompt.

## Files

| File | Used by | Content |
| --- | --- | --- |
| `draft-entry.system.md` | `draft.draft_entry` | about 800 words of instruction: who reads the entry, the voice (real-life scenes, cause-and-effect chains), what the model may use (the research sentences, the gene and everyday background) and must not add (numbers outside the snippets, other genotype links, other allele letters, certainty, advice), the job of each text, the angles of each layer's sections, a result and a section example for a made-up trait; no finding ids |
| `draft-entry.user.md` | `draft.draft_entry` | the facts: trait, gene, marker and alleles; each result with its genotype and the curator's label ("AC: Slow, the same result as CC") and headline, if any; the effect's paper; what the genes do (NCBI Gene); the trait's everyday Wikipedia text; up to 12 ranked snippets with their papers; how many sections each layer needs; the schema |
| `draft-entry.schema.json` | `draft.draft_entry` | `DraftProse.model_json_schema()` from `types.py`: description, two summaries, a list of sections per layer, a summary per marker and per result a headline tooltip, an outcome summary and a headline; `draft.prose_schema` names the plan's keys as required, leaves out a headline the curator wrote and sets each layer's number of sections (`draft.SECTION_COUNTS`: 3/4/3/3/4 to 4/5/4/4/5, as the hand-written alcohol entry) and each section's least length (180 characters; no maximum, which would slow Ollama's grammar; the cleaner cuts at 900); with no snippets the research layer needs only one section; sent without its titles, in the prompt and as Ollama's `format`; a test keeps it in sync |

## Prompt version

`draft.prompt_version(prompts_dir)` hashes every file in this folder (name and
bytes, in sorted order) into a 12-character id. Every run records it in
`run.json` (`llm.prompt_version`) and every model-drafted entry carries it in
`provenance.prompt_version`, so a draft can always be traced to the exact prompt
wording that produced it. Editing any file here, this README included, changes
the version; template-drafted entries carry `null` because no prompt was used.

A reply that is not JSON, or that keeps no slot, falls back to the template
drafter; only left-out sections and failed headlines are asked for again
(steps 5 and 7 below).

Regenerate the schema after a change to `DraftProse` (from the project root):

```powershell
py -3.12 -c "import json; from backend.services.research.types import DraftProse; open('curation/prompts/draft-entry.schema.json', 'w', encoding='utf-8', newline='\n').write(json.dumps(DraftProse.model_json_schema(), indent=2, ensure_ascii=False) + '\n')"
```

## Running with a model

The default is a local Ollama server, called on its native `/api/chat` with
the reply's JSON schema as `format` (the server keeps the reply to that shape),
`num_ctx` and `num_predict` per call, and streaming. Any other server is called
as an OpenAI-compatible `/chat/completions` endpoint in JSON mode, also
streamed. A model profile in `curation/models.json` may set
`reasoning_effort`, sent to such servers only: the Gemini profile sets
`"none"`, because Gemini 2.5 Flash's thinking would otherwise come out of the
same token allowance as the reply and leave the short rewrite and headline
calls empty.

```powershell
ollama pull qwen2.5:7b
ollama serve                      # http://127.0.0.1:11434
python -m backend.services.research "Lactose digestion ability"
```

Another endpoint or model is configured with environment variables (or with the
`--base-url` and `--model` options of the command):

| Variable | Default | Meaning |
| --- | --- | --- |
| `WHOAMI_LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | the endpoint; a URL with port 11434 is Ollama (`/api/chat`), any other gets `/chat/completions` appended |
| `WHOAMI_LLM_API` | from the URL | `ollama` or `openai`, when the port does not tell |
| `WHOAMI_LLM_MODEL` | `qwen2.5:7b` | model name at that endpoint |
| `WHOAMI_LLM_API_KEY` | none | sent as a Bearer token when set |
| `WHOAMI_LLM_FIRST_TOKEN_TIMEOUT` | `1800` | seconds for the first output of a call: loading the model and reading the prompt, which Ollama does before it sends anything |
| `WHOAMI_LLM_TIMEOUT` | `300` | idle timeout: seconds between two pieces of output; a slow model that keeps writing is never cut off |
| `WHOAMI_LLM_NUM_CTX` | `16384` | Ollama's context window per call (`--num-ctx`) |

The temperature is 0 and not configurable: the same prompt gives the same
draft (as far as Ollama on a CPU repeats itself), so measured runs differ only
by what was changed on purpose.

When no endpoint answers, the run says so in its warnings and uses the template
drafter; `--no-llm` skips the model on purpose. A draft call sends about
4-5k tokens and gets 2.5-3.5k back, so 16384 leaves room; every
call's prompt and reply tokens and tokens per second are in `run.json`
(`llm.exchanges`), and a prompt that fills 90 % of `num_ctx`, or leaves less
than the reply's token budget, is a warning. A reply that is not usable
JSON, or has no text, fails with the server's finish reason in the message:
`stop` means the model wrote something other than JSON, `length` that the
token allowance cut it off. A
smaller `num_ctx` (or model) that fits entirely on the GPU is much faster than
one that spills to the CPU: check `ollama ps`.

Every reply is cached under `curation/cache/llm/<sha256 of the request>.json`,
once it is accepted (a draft reply once it gives usable text), so asking
the same model the same thing again costs
nothing:
`python -m backend.services.research resume curation/runs/<run_id>` runs the
trait again from that run's saved responses and repeats only the model calls
that never finished (`--no-cache` asks again).

## What happens in a draft call

1. `draft-entry.user.md` is rendered with the facts. The results in it come
   from `templates.plan_entry`, the same plan the template drafter uses, so
   both drafters agree on the decision table.
2. The reply must be one JSON object (else `LLMError`); the `_meta` key the
   client adds is dropped. The schema sent with it (`draft.prose_schema`)
   names the plan's outcome keys and the markers' rsIDs as required
   properties, so a schema-bound model writes exactly those.
3. The draft starts from the template drafter's content, which carries the
   code's part: strategy, rules, tones, labels (the curator's results), card
   tooltips, evidence, keywords, limitations and the model limit summary.
4. Every model text is checked sentence by sentence, in the order of the
   page (`draft.Cleaner`). A sentence is dropped when it has a number (none
   in result texts, headlines and summaries; in a section only numbers a
   snippet states), medical advice ("dose", "doctor", "should avoid", ...),
   repeats a sentence of an earlier slot (case and punctuation ignored; one
   containing the other counts once the shorter has five words; or most of
   the content words are the same, in any order), or gives
   the wrong direction (another result's label in a result text, or
   "intermediate" under a dominant or recessive reading). A sentence right
   after a dropped one that opens by pointing back ("This change ...",
   "It ...") is dropped too, since it would point at nothing; it counts as
   `dropped_dangling`, the pipeline's gap, not the model's rule break (a
   pointing word in mid-sentence is not caught). A text past its
   length is cut at the last whole sentence. A summary or result text left
   empty gets the template's text for that field only; a result's texts are
   checked one by one. A section left empty, or cut below 60 characters,
   is left out.
5. A layer below its fewest sections (sections left out, or a server that
   ignored the counts) gets the missing ones in one more call: the same prompt with a short
   request at its end (what was left out and why, the titles already on the
   page, how many each layer needs), so Ollama reads only the new lines. A
   new section passes the same checks; a layer with no section at all gets
   the template's section.
6. Headlines: the curator's, else the model's when it names its label and
   has no digit, else "Your result: <label>.". The deciding marker's
   genotype meanings are built from the final headlines. Sections cite the
   snippets' findings; results cite the curator's declaration, then the GWAS
   hit.
7. Headlines that fell back to "Your result: <label>." are asked for once
   more in one short call (the trait and those labels only, a few seconds);
   a headline it returns stands only when it passes the same checks. This
   re-ask exists because qwen2.5:7b, the model used during development, let 10 of 91 slots
   fall back, nine of them bare-label headlines (`curation/measurements.md`).
8. The slot tally (slots kept, slots that fell back, sentences dropped by
   rule, plus `dropped_dangling`, which the warning line lists apart as
   "pipeline gaps", `sections_left_out`, `rewrite_calls`, `rewrite_kept`,
   `rewrite_failed`, `reask_calls` and `reask_kept`) goes to `run.json` (`tally`) and
   one warning line. A reply that keeps no slot raises `DraftError` and the
   run falls back to the template drafter.
9. Every request and reply is written to
   `curation/runs/<run_id>/llm/<nnn>-request.json` and `<nnn>-response.json`,
   so a run can be audited and replayed.
