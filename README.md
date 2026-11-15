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
sent as `?catalog=` on every request and remembered in the browser. A catalog
serves only approved entries, so the pipeline catalog stays empty until a
curator approves a draft; switch to `Manual` to see the hand-written ones.

## Curator mode

The curator routes edit files on disk, so they are opt-in per process:

```powershell
$env:WHOAMI_CURATOR = "1"; py -3.12 -m uvicorn backend.main:app --reload
```

The app then shows a `Curator` link: list drafts and catalog entries, preview
an entry exactly as the public pages render it, edit every text slot, read the
findings and the automatic checks, run the research pipeline for a trait, and
approve into a catalog. Approval writes a SHA-256 of the content into the
entry. An approved file saved through the curator is withdrawn at once and
shown as "needs re-approval"; a file edited elsewhere (an editor, a script)
stops being served at the next start of the API.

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
`curation/drafts/<trait_id>.json` (an existing draft is kept unless you pass
`--overwrite`). `py -3.12 -m backend.services.research replay
curation/runs/<run_id>` verifies the saved responses by hash and reproduces the
non-model steps offline.

Drafting uses a local model through Ollama's OpenAI-compatible endpoint when
one answers (`ollama pull llama3.1:8b`), any OpenAI-compatible endpoint with
`WHOAMI_LLM_BASE_URL`, `WHOAMI_LLM_MODEL` and `WHOAMI_LLM_API_KEY`, and a
deterministic template drafter otherwise (`--no-llm` forces it). Prompts live
under `curation/prompts/`; see `curation/prompts/README.md`.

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

`curation/EXPERIMENT.md` describes the protocol for comparing the hand-written
and the pipeline catalog: effort per phase in `curation/effort.csv`, blind
readability scores in `curation/readability.csv`, and the diff and report
commands under `backend/services/experiment`.

## Layout

See `ARCHITECTURE.md` for the flow, the schema, the evaluator rules and the
approval mechanism.

```text
backend/        FastAPI app: models, routes, services (catalog, ingest, evaluator,
                parsers, research pipeline, curator, experiment), tests
frontend/       React app: pages, components, hooks, generated API types
data/catalog/   manual/ and pipeline/ trait entries (approved ones are served)
curation/       seeds, prompts, drafts, runs (gitignored), experiment files
```
