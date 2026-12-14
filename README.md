# WHOAMI: genomic trait visualizer

An educational web app that reads a consumer DNA file (23andMe, AncestryDNA,
MyHeritage, FamilyTreeDNA, Living DNA, GEDmatch or a single-sample VCF) and
explains a small catalog of traits from the uploaded genotypes. Every trait
entry is one JSON file with reviewed wording, its markers, the evidence behind
it and an approval hash. Two catalogs share the same schema, evaluator and
pages: one written by hand, one drafted by a research pipeline and approved by
a human curator. Nothing is scored or predicted; an outcome is a reviewed
sentence selected by one marker's genotype.

Educational only, not medical advice.

## Run it in five commands

The API and the app each keep a terminal open. In the first terminal:

```powershell
py -3.12 -m pip install -r requirements.txt
py -3.12 -m uvicorn backend.main:app --reload            # API on http://127.0.0.1:8000
```

In a second terminal, from the repository root:

```powershell
cd frontend; npm ci
npm run dev                                              # app on http://127.0.0.1:5173
start http://127.0.0.1:5173
```

Upload a DNA file on the landing page. The header switch chooses the catalog
(`Pipeline` by default, `Manual` for the hand-written entries); the choice is
sent as `?catalog=` on every request and remembered in the browser. Both catalogs include approved entries. A catalog serves only approved entries;
new drafts appear after a curator approves them.

## Curator mode

The curator routes edit files on disk, so they are opt-in per process:

```powershell
$env:WHOAMI_CURATOR = "1"; py -3.12 -m uvicorn backend.main:app --reload
```

The app then shows a `Curator` link. All curation, pipeline or manual, is done
there; no file needs a text editor:

- **The list** on the left: every draft and catalog entry, searchable by name,
  id, rsID and state, filtered by kind (pipeline or manual, draft or catalog),
  with its state, errors, warnings and what a manual draft still misses. On a
  phone it folds into one bar.
- **The workspace**: the entry's header card (method, state, the run its
  draft came from) with the approval row (reviewer, "Approve → Pipeline
  catalog" or Manual; Force only when the checks report errors; Delete draft
  for drafts), and a bar that stays in view while you work: Save, Discard
  (back to the saved file) and the tabs Preview · Edit · Seed · Evidence ·
  Runs (a manual entry has Preview · Edit · Evidence). Unsaved edits, also in
  the seed form, are never dropped without a question.
- **Preview** shows the trait page, the catalog card, for every genotype of
  the primary marker and "not in file" the analysis card and the result page
  (computed by the real evaluator from a small fake upload), and the rsID
  page of each marker as it would be with the entry approved. It follows
  unsaved edits; on a wide screen Edit can show it beside the editor.
- **Edit**: every group folds, and so does each layer of the texts; sections
  can be added, removed and moved; every field has a 🔗 that links it to a
  whole source or to a place in a source (a finding: where, an optional
  quote, what it says, supports / contradicts / context). Unlinked fields are
  shown as a coverage figure ("Linked: 23 of 58 fields"), not as warnings.
- **New pipeline trait** opens the seed form; "Save & run" saves the seed and
  starts the first run. Later runs start from the trait's **Runs** tab ("Run
  again"), where each run is a card with its steps, checks and grouped
  warnings, and can be redrafted, compared, used as the trait's draft or
  cancelled while it runs.
- **New manual draft** creates an empty manual entry that you write field by
  field: sources, markers (rsID, gene, alleles, positions, a row per
  genotype), results and rules, texts, limitations and findings. It can be
  saved half-written; a list of what is still missing jumps to each field, and
  approval waits until nothing is. "Finish first pass" copies the complete
  draft to `thesis/first-pass/manual/` once, for the experiment.
- **The running indicator** at the bottom of the screen (on every page, also
  after a reload) shows each run with its time and step and a Cancel button,
  which asks first; a message says when a draft is ready. A cancelled run
  writes no draft. It can be redrafted only if its searches had finished.

Pipeline and manual entries never cross: a pipeline run or "Use this draft"
never replaces a manual draft (nor a draft file that cannot be read), and an
entry is approved into its own method's
catalog only. Deleting a draft is permanent (there is no trash folder; run
folders and first-pass copies stay). Approval writes a SHA-256 of the content
into the entry. An approved file saved through the curator is withdrawn at
once and shown as "needs re-approval"; a file edited elsewhere (an editor, a
script) stops being served at the next start of the API.

### Building a seed

The curator page starts a trait from a short form: its name, one or two
everyday names for it (strongly recommended: "Caffeine Processing Speed" alone
finds no paper), optionally known rsIDs and PMIDs. **Discover** runs the
searches without a model (about a minute) and proposes, each with the sentence
it comes from: markers, must-read papers, GWAS Catalog terms, trait phrases
("rapid caffeine metabolizer") and allele names ("*1F", with its letter
pre-filled only when a paper states it). Nothing is saved until you tick
suggestions and press **Save & discover again** (after adding markers) or
**Save & run**; the seed is stored in `curation/seeds.json`. A trait's seed is
edited later in its **Seed** tab. From the
terminal:

```powershell
py -3.12 -m backend.services.research discover "Caffeine Processing Speed" --also-known-as "caffeine metabolism"
py -3.12 -m backend.services.research accept curation/runs/<run_id>   # y/n per suggestion
```

The same operations from the terminal:

```powershell
py -3.12 -m backend.services.curator list
py -3.12 -m backend.services.curator check drafts lactose_intolerance
py -3.12 -m backend.services.curator approve lactose_intolerance --reviewer "Your Name"
py -3.12 -m backend.services.curator diff lactose_intolerance
```

A manual entry is approved into the manual catalog and a pipeline entry into
the pipeline catalog; replacing an approved file needs `--overwrite`.

## Research pipeline

```powershell
py -3.12 -m backend.services.research "Lactose digestion ability"
```

The pipeline reads `curation/seeds.json` (known markers, must-read papers,
ontology terms), fetches the GWAS Catalog, Europe PMC and RefSNP, resolves
every marker to forward-strand alleles and GRCh37/GRCh38 positions, builds
findings, drafts the entry and runs the automatic checks. Every run leaves
`curation/runs/<run_id>/` with the saved responses, the timing, the model
exchanges and the first-pass draft; the working copy lands in
`curation/drafts/pipeline/<trait_id>.json` (an existing pipeline draft is kept unless you pass
`--overwrite`). `py -3.12 -m backend.services.research replay
curation/runs/<run_id>` verifies the saved responses by hash and reproduces the
non-model steps offline.

Manual working drafts use `curation/drafts/manual/<trait_id>.json`, so both
methods can have an editable draft of the same trait. Existing flat draft
files remain readable in place. Draft API requests use `?method=manual` or
`?method=pipeline`; CLI `check` and `approve` accept `--method` to select a
counterpart when both exist.

A run has no time limit: a slow local model is slow, not broken. A call
fails only when the model sends nothing for `WHOAMI_LLM_FIRST_TOKEN_TIMEOUT`
seconds (default 1800: loading and reading the prompt) or stops for
`WHOAMI_LLM_TIMEOUT` seconds (default 300) in the middle of its reply
(`--deadline SECONDS` skips model steps after a limit if you want one). Model
replies are cached in `curation/cache/llm/`, so an interrupted run continues
where it stopped:

```powershell
py -3.12 -m backend.services.research resume curation/runs/<run_id>
```

The **effect** of a trait is stated by the curator, not guessed from the
findings: `effect` in `curation/seeds.json` names the marker, the allele on
the forward strand (the seed form looks the rsID up in dbSNP and offers its
letters), a short result for each genotype (at most 24 characters, no digits,
optionally with a headline) and, optionally, the PMID of the paper that states
it. With it the draft is a decision table whose results are the labels on the
cards ("Fast", "Slow"); without it the entry only explains the markers and the
run suggests effects. What one copy means is worked out from the results: the
same as two copies reads as dominant (likely), the same as none as recessive
(less likely), anything else as unclear (uncertain). Two copies are always
likely and none less likely, so the likelihood filter keeps working; on the
cards, likely and less likely share one neutral badge and uncertain is amber.

```json
"effect": {"rsid": "rs762551", "allele": "A", "results": {"no_copies": {"label": "Slow"}, "one_copy": {"label": "Slow"}, "two_copies": {"label": "Fast"}}, "pmid": "16522833"}
```

The older `means` and `inheritance` fields still load (saved run inputs carry
them), but drafting refuses an effect without `results`.

Without a PMID the run picks the effect's paper itself: the first paper whose
title names the marker (or its gene) and a word of the trait's name (else one
whose title has such a word and whose abstract names the marker). The
editor then asks you to check that it states the effect; if no title fits,
approval is blocked until you enter a PMID. The evidence level is strong when
the GWAS Catalog lists a genome-wide association of the deciding marker with
the trait, moderate when two or more papers name the marker or its gene and
the trait, limited otherwise; you can change it in the editor.

The pipeline finds and cites the evidence. A **sentence scan** reads every
fetched paper without a model: a sentence that names the rsID (or a declared
allele name), the trait or one of its phrases and exactly one allele, with no
negation ("not associated"), becomes a supporting finding marked "(sentence
scan)"; its quote must name the allele and state the trait. Each such finding is
offered as an effect suggestion with its sentence (Discover runs the scan
too), and the checks warn when one names the other allele of a declared
effect.

The model no longer reads papers: it only writes the friendly texts from the
facts, the results and 3-5 sentences chosen by rule. Searches fetch 10 papers
per term; `--limit 20` widens them. Markers are only the seed's: a
GWAS lead marker is a suggestion, never added on its own. Two optional fields
help the scan read papers that describe the trait in other words or name an
allele another way: `phenotype_terms` (phrases that mean the trait in its own
direction, for example `"rapid caffeine metabolizer"`) and `allele_aliases`
(`{"rs762551": {"*1F": "A"}}`, forward strand). `resume` picks up these and
the `effect` without asking anything again.

Drafting uses a model from `curation/models.json`, chosen in the curator UI
(the "Model that writes the text" list): Qwen 2.5 7B, 14B or 32B through a
local Ollama (`ollama pull qwen2.5:14b`). Models use temperature 0 for
repeatable drafts, as far as the runtime allows. "No model" uses the
deterministic template drafter. The command line reads `WHOAMI_LLM_BASE_URL`
and `WHOAMI_LLM_MODEL` (`--no-llm` forces the template).
The prompt gets the facts, the results, up to 12 research sentences ranked by
how much they tell, what the genes do (NCBI Gene) and the trait's everyday
Wikipedia text, and asks for as many sections as the hand-written alcohol
entry (17 to 22). Prompts live under `curation/prompts/`; see
`curation/prompts/README.md`. Wikipedia asks automated clients for a
contact: set `WHOAMI_CONTACT` to a URL or address of yours to add it to the
user agent.

### Comparing models

In the curator, open a trait's **Runs** tab. "Redraft" drafts a saved run
again with the chosen model from the same saved research (no new searches),
so every model reads the same input; "Use this draft" makes a run's draft the
trait's draft (the run marked "In use" is the current one); ticking two runs
shows them side by side with their measures.
Every run keeps its automatic measures in `run.json` (`metrics`: sections,
words, readability, jargon and everyday words, copying from the sources,
speed, the share of the model on the GPU) and its slot tally (`tally`).

```powershell
# blind versions of a trait for rating (each model's newest draft and the
# hand-written entry), with the key in a separate file
py -3.12 -m backend.services.experiment blind alcohol_flush
# fill thesis/model-ratings.csv by version letter, then:
py -3.12 -m backend.services.experiment models --out thesis/model-comparison.md --csv thesis/model-comparison.csv
```

The table's "Problems" name any trait whose versions read different inputs
(another research run, effect, phenotype terms, allele names or prompt
version, or a draft without all of the gene and Wikipedia text), so redraft one
research run with every model. One local model drafts at a time: while it
does, the curator refuses every other local draft and redraft (it would wait
in Ollama's queue, and the wait would count as drafting time); the buttons
say so instead of failing. A run stopped while drafting (the API restarted)
or cancelled keeps its research, and
Redraft resumes it. A cancel takes effect at the next step, request or line of
the model's reply; while a local model is still loading or reading the prompt
it waits for its first output ("Stopping…").

The run-day protocol is in `thesis/EXPERIMENT.md` ("Model comparison").
Readability scores reward short plain sentences, not interesting ones (the
hand-written alcohol entry scores harder than a short model draft), so the
blind human ratings are the main quality evidence.

## Checks

```powershell
py -3.12 -m pytest backend -p no:cacheprovider -q
py -3.12 -m ruff check backend
py -3.12 -m black --check backend
py -3.12 -m mypy --config-file mypy.ini backend
cd frontend; npm run lint; npm run api:check; npm run build
```

`api:check` verifies that `frontend/openapi.json` and the generated
TypeScript types match; regenerate both with `npm run api:generate` after an
API change. The GitHub workflow in `.github/workflows/ci.yml` runs the same
commands.

## Thesis experiment

The application and its catalogs are independent of the recorded thesis
experiments. See [thesis/README.md](thesis/README.md) for the evidence inventory,
archive location and historical-layout export instructions.

`thesis/EXPERIMENT.md` describes the protocol for comparing the hand-written
and the pipeline catalog: effort per phase in `thesis/effort.csv`, blind
readability scores in `thesis/readability.csv`, and the diff and report
commands under `backend/services/experiment`.

## Layout

See `ARCHITECTURE.md` for the flow, the schema, the evaluator rules and the
approval mechanism.

```text
backend/        FastAPI app: models, routes, services (catalog, ingest, evaluator,
                parsers, research pipeline, curator, experiment), tests
frontend/       React app: pages, components, hooks, generated API types
data/catalog/   manual/ and pipeline/ trait entries (approved ones are served)
curation/       application seeds, models, prompts, local drafts, runs and caches
thesis/         protocols, measurements, first-pass snapshots and experiment evidence
```
