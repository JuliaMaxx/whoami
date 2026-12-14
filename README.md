# WHOAMI - Genomic Trait Visualizer

WHOAMI is an educational web application for exploring how selected genetic
markers relate to human traits. Upload a consumer DNA export, inspect the
observed genotypes, and follow each result back to its decision table, research
findings and sources.

The project includes a React interface, a FastAPI backend, two reviewed trait
catalogs, and an optional curator workspace with a research-assisted drafting
pipeline. The application runs independently of the thesis experiment archives.

**Educational use only.** Results describe the associations and limitations in
the catalog; they are not medical advice, diagnoses or calibrated predictions
of an individual's phenotype.

![WHOAMI upload page with the DNA file drop zone](readme-assets/screenshots/upload.png)

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Requirements](#requirements)
- [Clone and run](#clone-and-run)
- [Try the synthetic demo](#try-the-synthetic-demo)
- [Supported DNA files](#supported-dna-files)
- [Catalogs and interpretation](#catalogs-and-interpretation)
- [Curator workspace](#curator-workspace)
- [Research pipeline and optional local models](#research-pipeline-and-optional-local-models)
- [Configuration](#configuration)
- [Architecture and repository layout](#architecture-and-repository-layout)
- [API](#api)
- [Development and checks](#development-and-checks)
- [Thesis material](#thesis-material)
- [Troubleshooting](#troubleshooting)

## Features

- **DNA upload and analysis:** seven supported export formats, marker coverage,
  genotype observations and explanations of unavailable results.
- **Two catalogs:** switch between human-written entries and entries drafted by
  the research pipeline and subsequently reviewed by a human curator.
- **Evidence-based browsing:** search traits, genes and rsIDs; filter by category
  and evidence level; explore traits without uploading a file.
- **Layered explanations:** simple, genetic and technical perspectives, practical
  takeaways, research spotlights, sources and limitations.
- **Traceable results:** inspect which marker and genotype selected the reviewed
  outcome, with genome-build and allele checks.
- **Curator workspace:** create and edit entries, link text fields to evidence,
  preview public pages, validate drafts and approve catalog content.
- **Research-assisted drafting:** discover papers and markers, resolve variants,
  draft with templates or local Ollama models, and compare saved runs.

## Screenshots

These images show the running application with the pipeline catalog selected.
The curator was enabled for capture. The analysis uses the bundled synthetic
example, which contains no real person's genetic data.

### Trait catalog

Browse approved entries, filter the catalog, and open a trait's evidence and
explanation without uploading DNA.

![Pipeline trait catalog with search and evidence filters](readme-assets/screenshots/catalog.png)

### Analysis results

Review the detected file format, marker coverage and genotype-selected trait
results, then open a card for its interpretation trace.

![Analysis of the synthetic demo showing trait results and marker coverage](readme-assets/screenshots/analysis.png)

### Trait explanation

Read the same trait at different levels of detail and inspect its sources,
markers and scientific limitations.

![Earwax Type detail page with simple, genetic and technical explanation tabs](readme-assets/screenshots/trait-detail.png)

### Curator workspace

Inspect approved entries or drafts, edit their content, manage seeds, preview
public pages and review pipeline runs.

![Curator workspace previewing the approved Earwax Type pipeline entry](readme-assets/screenshots/curator.png)

## Requirements

| Requirement | Purpose |
| --- | --- |
| Git | Clone the repository. |
| Python 3.12 | Backend and development tools; this is the version used in CI. |
| Node.js 22.12 or newer within the 22.x line, with npm | Frontend; CI uses Node 22. |
| A modern web browser | Application interface. |
| Ollama and a downloaded model, optional | Local model-assisted drafting only. |

The repository's frontend tooling requires Node `^20.19.0` or `>=22.12.0`.
The instructions below use Node 22. No database, cloud model API key or Ollama
installation is required to browse the included catalogs or analyze a DNA file.
Installing dependencies and acquiring new research require internet access.
The interface also requests web fonts from Google Fonts, with local fallbacks.

## Clone and run

The API and frontend are separate processes. Keep both terminals open while
using the application. Run backend commands from the repository root.

### 1. Clone the repository

```sh
git clone https://github.com/JuliaMaxx/genomic-trait-visualizer.git
cd genomic-trait-visualizer
```

If you use an SSH key with GitHub, the equivalent remote is
`git@github.com:JuliaMaxx/genomic-trait-visualizer.git`.

### 2. Install and start the backend

**Windows - PowerShell:**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

These commands call the virtual environment directly, so PowerShell script
activation is not required.

**macOS / Linux - bash or zsh:**

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

The API starts at <http://127.0.0.1:8000>. Its interactive documentation is at
<http://127.0.0.1:8000/docs>. The root URL is not the application interface.

### 3. Install and start the frontend

Open a **second terminal** in the cloned repository.

**Windows - PowerShell:**

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

**macOS / Linux:**

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

`npm.cmd` avoids PowerShell's restriction on the `npm.ps1` wrapper. In a shell
where `npm` already works, either form is suitable on Windows.

### 4. Open the application

Visit **<http://127.0.0.1:5173>**.

- Open **Trait catalog** or **rsID catalog** to browse without a DNA file.
- Use **Pipeline / Manual** in the header to choose the catalog.
- Upload a supported file and select **Continue to analysis** to see results.

Stop each development server with `Ctrl+C` in its terminal. On subsequent runs,
start the two servers again; reinstall dependencies when their manifests or
lockfiles change.

## Try the synthetic demo

You can try the complete upload flow without using personal DNA data:

1. Start the API and frontend using the steps above.
2. Select the **Pipeline** catalog in the header.
3. Upload [readme-assets/examples/demo-23andme.txt](readme-assets/examples/demo-23andme.txt).
4. Select **Continue to analysis**.
5. Open a result card to inspect its observed genotype and interpretation.
6. Switch to **Manual** to compare the catalog's wording and evidence coverage.

The demo contains 14 synthetic, forward-strand GRCh37 marker calls in a
23andMe-style text export. It is an application example, not a real genome or a
biologically validated individual. Reloading the page clears the selected file;
the catalog preference is remembered in the browser.

## Supported DNA files

| Source | Accepted structure |
| --- | --- |
| 23andMe | Text/TSV export with rsID, chromosome, position and genotype. |
| AncestryDNA | Text/TSV export with separate allele columns. |
| MyHeritage | CSV genotype export. |
| FamilyTreeDNA | CSV export with a `Result` column. |
| Living DNA | Raw text/TSV genotype export. |
| GEDmatch | Recognized raw genotype export. |
| VCF | Single-sample VCF with genotype information. |

Use an uncompressed UTF-8 text file (`.txt`, `.tsv`, `.csv` or `.vcf`). The API
limits uploads to **64 MiB**. A file extension alone does not determine its
format: the backend examines headers and content.

The evaluator checks marker positions against the catalog's GRCh37/GRCh38
placements. Missing calls, unsupported genotypes, build conflicts or other
unusable observations produce an unavailable result rather than a guessed
interpretation. Supported marker placements are autosomal (chromosomes 1-22).

### Upload handling

The browser sends the selected file to the configured API. The application
parses it for the requested analysis and does not save a genome to its catalogs
or an application database. The selected file is held in browser memory for
further trait requests. Multipart handling can use temporary files for larger
uploads, so this is not a guarantee of memory-only processing at the server.

Research acquisition and model drafting are separate curator operations; they
do not use an uploaded user's genome as model input. If you change
`VITE_API_URL`, uploads go to that configured server rather than necessarily
remaining on your own machine.

## Catalogs and interpretation

Catalog JSON files are part of the application and remain in the repository:

| Catalog | Location | Included entries |
| --- | --- | --- |
| Manual | `data/catalog/manual/` | 7 human-written entries. |
| Pipeline | `data/catalog/pipeline/` | 11 pipeline-origin entries reviewed and approved by a curator. |

Both catalogs include alcohol flush reaction, blond hair association, anxiety
response to caffeine, earwax type, hair curl tendency, hair thickness and photic
sneeze reflex. The pipeline catalog also includes bitter taste response,
caffeine processing speed, eye color and lactose digestion ability.

Each entry contains its markers, genomic placements, interpretation strategy,
reviewed text, sources, findings, limitations and provenance. Decision-table
entries map a usable genotype to a reviewed outcome; educational entries explain
the marker without deriving a personal phenotype. The evaluator does not
calculate a polygenic score or infer new biological rules with a language model.

Only entries with a valid approval status and matching SHA-256 content hash are
served. Editing an approved entry requires re-approval. Approval records an
editorial review; it does not establish clinical validity. Catalogs load at API
startup, and curator approval/save operations refresh the affected catalog.
After editing catalog files externally, restart the API.

## Curator workspace

Curator mode is disabled by default. To enable it, stop the API and restart it
with `WHOAMI_CURATOR=1`.

**Windows - PowerShell, from the repository root:**

```powershell
$env:WHOAMI_CURATOR = "1"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

**macOS / Linux, with the virtual environment activated:**

```sh
WHOAMI_CURATOR=1 python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Refresh the frontend and open **Curator**. Its routes write files on disk and
have no authentication layer; use this mode as a trusted local authoring tool.
To return to public mode, remove the variable and restart the API. In PowerShell,
use `Remove-Item Env:WHOAMI_CURATOR`.

### Authoring workflow

1. Choose **New manual draft** to write an entry, or **New pipeline trait** to
   prepare a seed and run research.
2. Edit the wording, sources, markers and genotype interpretation. Manual drafts
   can be saved while incomplete; missing fields are listed in the editor.
3. Link fields to sources and findings in the evidence tools. Preview the trait
   page, cards, analysis states and rsID pages before approval.
4. Review validation errors, warnings, allele direction, evidence and limitations.
5. Enter the reviewer's name and approve into the entry's own catalog.

Manual and pipeline working drafts use separate paths:

```text
curation/drafts/manual/<trait_id>.json
curation/drafts/pipeline/<trait_id>.json
```

Both methods can have drafts for the same trait. Pipeline output does not replace
its manual counterpart. Legacy flat draft paths remain readable. Saving changes
to an approved entry withdraws its approval until reviewed again. Deleting a
draft permanently removes that working copy.

**Finish first pass** preserves a complete manual draft once under
`thesis/first-pass/manual/` for the thesis comparison. These local snapshots are
ignored by Git.

### Curator CLI

With the virtual environment activated, use the same operations from the
repository root. On Windows without activation, replace `python` with
`.\.venv\Scripts\python.exe`.

```sh
python -m backend.services.curator list
python -m backend.services.curator check pipeline earwax_type
python -m backend.services.curator check drafts my_trait --method manual
python -m backend.services.curator approve my_trait --method manual --reviewer "Your Name"
```

The last two commands assume that you have created a manual draft named
`my_trait`. Replacing an existing approved entry requires `--overwrite`.
Specify `--method manual` or `--method pipeline` when both draft counterparts
exist. The CLI writes files even when the HTTP curator mode is disabled.

## Research pipeline and optional local models

The pipeline acquires research from the GWAS Catalog and Europe PMC, resolves
markers with RefSNP, builds findings and generates a draft for human review.
NCBI Gene summaries and Wikipedia provide additional background for drafting.
Seeds live in [curation/seeds.json](curation/seeds.json), model profiles in
[curation/models.json](curation/models.json), and prompts in
[curation/prompts/](curation/prompts/README.md).

A curator declares the effect marker, forward-strand allele and genotype result
labels in the seed. Search suggestions do not become accepted biological rules
without review. The language model writes explanatory text from supplied facts;
it does not approve entries or analyze uploaded DNA.

### Template drafting

The pipeline can acquire research and draft without installing a model:

```sh
python -m backend.services.research "Lactose digestion ability" --no-llm
```

This still needs internet access to acquire research. It writes local run
artifacts and a pipeline draft; it does not modify the approved catalog.

### Ollama drafting

Install Ollama separately and make its local server available. Download one of
the models listed in `curation/models.json`, for example:

```sh
ollama pull qwen2.5:7b
```

If Ollama is not already serving requests, start it with `ollama serve` in
another terminal. The configured local endpoint is `http://127.0.0.1:11434`.
The other supplied profiles are `qwen2.5:14b` and `qwen2.5:32b`; larger models
require more memory and can be much slower when offloaded to the CPU.

In curator mode, choose the model in the seed/run controls. For a terminal run:

```sh
python -m backend.services.research "Lactose digestion ability" --model qwen2.5:7b
```

The **Runs** tab can redraft saved research with another model, compare two runs,
or adopt a run's output as the pipeline working draft. Only one local model
operation is allowed at a time in the application process.

### Discovery, saved runs and replay

```sh
python -m backend.services.research discover "Caffeine Processing Speed" --also-known-as "caffeine metabolism"
python -m backend.services.research accept curation/runs/<run_id>
python -m backend.services.research replay curation/runs/<run_id>
python -m backend.services.research resume curation/runs/<run_id>
```

Replace `<run_id>` with an actual run directory. `discover` proposes seed inputs;
`accept` asks which suggestions to save. `replay` verifies response hashes and
reproduces non-model steps offline. `resume` reuses saved research and accepted
model-reply caches where available.

Run folders under `curation/runs/` contain saved responses, draft output, timing,
checks and model exchanges. RefSNP and model caches live under `curation/cache/`.
Both locations, along with working drafts, are ignored by Git.

A model call waits up to 1,800 seconds for initial output and 300 seconds between
subsequent output by default. There is no default total-run deadline. Cancelling
while a model loads may wait until its first output. See
[ARCHITECTURE.md](ARCHITECTURE.md) for the pipeline and cancellation details.

## Configuration

The frontend works with its defaults; a local `.env` file is optional. To create
one, copy `frontend/.env.example` to `frontend/.env` and adjust:

```dotenv
VITE_API_URL=http://127.0.0.1:8000
VITE_DEFAULT_CATALOG=pipeline
```

Restart Vite after changing its environment. The header switch overrides the
initial catalog selection and persists that preference in browser storage.
Backend settings below are process environment variables; a root `.env` file is
not automatically loaded by the documented startup command.

| Variable | Default / purpose |
| --- | --- |
| `WHOAMI_CURATOR` | Set to `1` to enable writable curator HTTP routes. |
| `WHOAMI_CATALOG_ROOT` | Override the catalog root containing `manual/` and `pipeline/`. |
| `WHOAMI_DRAFTS_DIR` | Override the working draft directory. |
| `WHOAMI_SEEDS_PATH` | Override the curator/discovery seed file. |
| `WHOAMI_MODELS_PATH` | Override the curator model profile list. |
| `WHOAMI_RUNS_DIR` | Override the curator run-history directory. |
| `WHOAMI_REFSNP_CACHE` | Override the curator/checks RefSNP cache. |
| `WHOAMI_FIRST_PASS_DIR` | Override first-pass storage; defaults to `thesis/first-pass/` in this layout. |
| `WHOAMI_CONTACT` | Add a contact URL or address to research-service user agents. |
| `WHOAMI_LLM_BASE_URL` | CLI model endpoint; default `http://127.0.0.1:11434/v1`, using Ollama's native chat API. |
| `WHOAMI_LLM_MODEL` | CLI model; default `qwen2.5:7b`. The curator UI uses model profiles. |
| `WHOAMI_LLM_FIRST_TOKEN_TIMEOUT` | Initial model-output timeout in seconds; default `1800`. |
| `WHOAMI_LLM_TIMEOUT` | Timeout between model output chunks; default `300` seconds. |
| `WHOAMI_LLM_NUM_CTX` | Model context window; default `16384`. |
| `VITE_API_URL` | Frontend API base URL; default `http://127.0.0.1:8000`. |
| `VITE_DEFAULT_CATALOG` | Initial frontend catalog; default `pipeline`, or set `manual`. |

## Architecture and repository layout

```text
DNA file -> format detection -> provider parser -> marker observations
         -> reviewed decision table -> result and interpretation trace

Trait seed -> research acquisition -> variant resolution -> findings
           -> template/local-model draft -> human review -> approved catalog
```

| Component | Technology / responsibility |
| --- | --- |
| Frontend | React 19, TypeScript, React Router, Vite 8 and Tailwind CSS 4. |
| Backend | FastAPI, Pydantic and Uvicorn. |
| Catalog storage | Versioned JSON entries with schema validation and approval hashes. |
| Research | Python acquisition, evidence processing, drafting and replay modules. |
| Optional model runtime | Local Ollama, with Qwen 2.5 profiles. |
| Verification | pytest, Ruff, Black, mypy, ESLint and generated OpenAPI types. |

```text
backend/
  main.py                 API factory and startup
  models/                 Trait, draft and API schemas
  routes/                 Public endpoints and opt-in curator API
  services/               Catalog, parsing, evaluation, curation and research
  tests/                  Unit/integration tests and synthetic fixtures
frontend/
  src/                    React pages, components, hooks and API client
  openapi.json            Committed API contract
  package-lock.json       Frontend dependency lockfile
data/catalog/
  manual/                 Approved human-written entries
  pipeline/               Approved pipeline-origin entries
curation/
  seeds.json              Research starting points
  models.json             Local model profiles
  prompts/                Drafting instructions and response schema
  drafts/, runs/, cache/  Local artifacts, ignored by Git
thesis/                   Protocols, review notes and research tooling
  experiments/, runs/,
  first-pass/, cache/     Separate local evidence, ignored by Git
readme-assets/
  screenshots/            Application screenshots used in this README
  examples/               Synthetic demo upload
.github/workflows/ci.yml  Automated backend and frontend checks
ARCHITECTURE.md           Detailed schema, evaluation and pipeline design
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the complete implementation guide.

## API

With the backend running, use [Swagger UI](http://127.0.0.1:8000/docs) or
[ReDoc](http://127.0.0.1:8000/redoc). Public requests select a catalog with
`?catalog=pipeline` or `?catalog=manual`; the default is `pipeline`.

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/traits/` | List approved traits. |
| `GET` | `/traits/{trait_id}` | Get a trait's explanation and evidence. |
| `POST` | `/analyze/` | Analyze a multipart DNA `file` against the catalog. |
| `POST` | `/traits/{trait_id}/evaluate` | Evaluate one trait against an uploaded file. |
| `GET` | `/rsids/` | List catalog markers. |
| `GET` | `/rsids/{rsid}` | Inspect a marker and linked traits. |
| `GET` | `/search/?q=...` | Search the active catalog. |

Example from the repository root, using `curl` (`curl.exe` in PowerShell):

```sh
curl "http://127.0.0.1:8000/traits/?catalog=pipeline"
curl -X POST "http://127.0.0.1:8000/analyze/?catalog=pipeline" -F "file=@readme-assets/examples/demo-23andme.txt"
```

Curator endpoints appear under `/curator` only when enabled. The committed
[OpenAPI schema](frontend/openapi.json) and
[generated TypeScript types](frontend/src/types/generated-api.ts) describe the
full contract.

## Development and checks

Run backend checks from the repository root in the active Python environment.
On Windows without activation, use `.\.venv\Scripts\python.exe` in place of
`python`.

```sh
python -m pytest backend -p no:cacheprovider -q
python -m ruff check backend
python -m black --check backend
python -m mypy --config-file mypy.ini backend
```

Run frontend checks from `frontend/` (`npm.cmd` on PowerShell if needed):

```sh
npm run lint
npm run typecheck
npm run api:check
npm run build
```

After changing API models or routes, regenerate the schema and client types.
The Python environment must be active so the exporter can import the backend:

```sh
cd frontend
npm run api:generate
```

Alternatively, export the schema from the repository root using the virtual
environment's Python, then regenerate the TypeScript file from `frontend/`:

```sh
python backend/export_openapi.py
cd frontend
npx openapi-typescript openapi.json -o src/types/generated-api.ts
```

To install and run the repository's pre-commit hooks:

```sh
python -m pre_commit install
python -m pre_commit run --all-files
```

The GitHub Actions workflow runs backend tests/static checks and frontend lint,
API type checks and builds. The local frontend hook entries use Windows `cmd`;
on macOS/Linux, run the frontend commands above directly.

### Preview a frontend build

Keep the API running, then run from `frontend/`:

```sh
npm run build
npm run preview -- --host 127.0.0.1 --port 5174
```

Open <http://127.0.0.1:5174>. Port 5174 is allowed by the backend's development
CORS configuration. Vite's preview serves the frontend only; it does not start
the API or replace a production deployment setup.

## Thesis material

The project code and approved catalogs are separate from the thesis research
records. [thesis/README.md](thesis/README.md) explains the evidence layout,
relocation, archives and historical experiment tooling.

Protocols, review notes, measurement CSVs and research tooling are kept in Git.
Large experiment bundles, raw source runs, first-pass snapshots, caches, blind
sheets and generated reports are ignored. **A fresh clone does not include that
local evidence.** Running the application does not require it; reproducing the
historical measurements requires the separately preserved experiment archives
and their runtime/model inputs.

The shared report/diff implementation remains in `backend/services/experiment`
because curator functionality also uses it. Reporting reads preserved thesis
inputs and local run history, with support for older `curation/` layouts.

```sh
python -m backend.services.experiment report --out thesis/report.md
python -m backend.services.experiment blind alcohol_flush
python -m backend.services.experiment models --out thesis/model-comparison.md --csv thesis/model-comparison.csv
```

Blind model comparison requires saved measured drafts; it will not have those
inputs in a fresh clone. Reports can be incomplete when evidence is absent.
The controlled experiment records 54 completed executions, with scientific
review still recorded as pending; execution completion alone is not validation
of its scientific conclusions.

## Troubleshooting

| Symptom | Check or fix |
| --- | --- |
| `py -3.12` / `python3.12` is unavailable | Install Python 3.12 and create the environment with that interpreter. |
| Imports fail when starting Uvicorn | Run from the repository root and use the Python environment where `requirements.txt` was installed. |
| PowerShell blocks `Activate.ps1` or `npm.ps1` | Use the explicit virtual-environment Python path and `npm.cmd` shown above. |
| Node engine warnings or frontend installation fails | Check `node --version`; use the supported Node version, then run `npm ci`. |
| UI cannot load traits or analysis | Confirm the API is running, visit `/docs`, and check `VITE_API_URL`; restart Vite after changes. |
| Port 5173 or 8000 is occupied | Stop the conflicting process, or use another port and update the API URL/CORS configuration as needed. |
| Browser reports a CORS error | The backend permits `localhost` and `127.0.0.1` on ports 5173 and 5174; use one of those frontend origins. |
| A file is rejected | Extract any ZIP/GZIP archive first; provide a supported UTF-8 export under 64 MiB. VCF input must have one sample. |
| A trait is unavailable | Inspect its marker trace for missing calls, unsupported alleles or build/position conflicts. |
| An edited catalog entry disappears | Its approval hash no longer matches. Review and re-approve it through the curator. |
| Curator link is missing | Set `WHOAMI_CURATOR=1` in the API process, restart the API and refresh the browser. |
| A model is unavailable | Confirm Ollama is running, the chosen model is downloaded and its configured endpoint is reachable. Template drafting needs no model. |
| A model run appears idle | Loading/prompt processing can take time, particularly on CPU. Inspect the active run and configured timeouts. |
| No historical experiment files after cloning | They are intentionally ignored by Git; obtain the separate thesis evidence archive. |
