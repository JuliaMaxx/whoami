# whoami: reassessment and roadmap (14 November 2026)

**Verdict.** The research and publication machinery built in Stages 2 to 7 works as software, but the product does not exist today. The committed frontend is the original UI compiled against the legacy API and fails type-checking with 85 errors, search and rsID routes are stubs, only 23andMe Build 37 uploads are accepted, no real trait is publishable, and the pipeline's drafts are boilerplate rather than usable text. The right move is to keep the parsers, the original React UI, the source acquisition and the strict genotype-compatibility checks, and to replace the three-generation model stack and the seven-command publication ritual with one trait-entry schema that carries every piece of UI text, a decision-table evaluator, a content-hash approval, and two catalog folders with a switch. Six stages, the first of which gets the original UI rendering on the new contract.

## Diagnosis

**What I verified, on copies of the repository in the scratchpad.** Nothing in the project was modified.

| Check | Result |
| --- | --- |
| Backend test suite, Python 3.12, all pins installed | 758 passed, 65 failed, 33 skipped; all 65 failures are one error, `Source hash mismatch: response-001`, in the Stage 5 research tests; ruff, mypy and black pass; live OpenAPI equals the committed snapshot; Stage 7 HTTP tests pass |
| Frontend `tsc --noEmit` | 85 errors in 11 files; every error is a page or util reading a legacy field that the Stage 7 contract removed |
| Frontend `vite build`, `eslint`, generated types | Build passes only because the script omits `tsc`; eslint passes; `generated-api.ts` matches `openapi.json` |
| Stage 5 frozen fixture | All five response files carry exactly one extra trailing newline; removing it reproduces every recorded SHA-256 |
| Local LLM hardware | 63 GB RAM, 16-core CPU, no NVIDIA GPU, Ollama not installed |

**State of each layer.**

- **Runtime catalog.** The API loads only releases listed in a JSON file named by `WHOAMI_ACTIVE_RELEASE_SET`, each verified by manifest and checksum hashes. Without that variable the server refuses to start. The repository holds only fictional releases. The one real dossier, rs671, was never approved. So a normal start of the app shows nothing.
- **Interpretation.** Published traits support two strategies: `allele_count` for one marker and `educational`. There is no outcome such as "likely to digest lactose", no multi-marker trait, no result wording, and one trait per release. The audits pushed the project here for good reasons, but the product the thesis needs was never put back on top.
- **Public API versus frontend.** The seven routes still exist, but `TraitCatalogSummary` lost `simple_summary`, `technical_summary`, `evidence_level`, `keywords`; `TraitCatalogDetail` lost the explanation layers and `rules`; `TraitAnalysisSummary` lost `result`, `rule_statuses`, `category`, `description`; sources lost `reference` and `notes`. The pages were never migrated, so the UI is unusable at runtime even though it builds. Search returns an empty list, the rsID list is empty and the rsID detail returns 404 by design.
- **DNA upload.** The public path accepts only files whose comments say 23andMe, Build 37 and plus strand. The other six formats and GRCh38 files get HTTP 415. All seven parsers still exist with about 2,200 lines of passing tests, but nothing reaches them. Only the 23andMe parser preserves the raw genotype string that strict matching needs.
- **Research pipeline.** Stage 5 searches GWAS Catalog ontology terms and Europe PMC, saves responses with hashes, extracts fields conservatively and drafts text from templates. The frozen lactose run shows the limits: it retrieved rs6563275 from a Fulani GWAS and an unresolved "T-13910" record, found no LCT marker, and drafted sentences like "Researchers reported a link involving rs6563275". It does not read abstracts, does not resolve marker positions or alleles, and has no language model, so it cannot produce an executable rule or readable text yet.
- **Review and publication.** Four review scopes with fingerprints, numbered revisions, a decision log, candidate build, manifest, approval, checksums and release sets amount to roughly 1,600 lines of code and 2,600 lines of tests. Publishing one trait takes seven commands with hashes pasted by hand, and an approved trait still only reaches the app after editing a release-set file and restarting. This is the direct cause of goal 2 not existing.
- **Model layers.** Three generations coexist: the legacy v2 catalog and API models, the curation dossier models, and the published 3.1 plus reviewed API models. Together they are about 1,250 lines of Pydantic for a five-trait application.
- **Legacy engine.** The 730-line legacy catalog module, `trait_service.py` and the v2 models are still imported through the services package and still lazily load `data/traits.json`. Only legacy tests exercise them. They are dead code for the product.
- **Smaller defects.** Importing `dna_service.py` creates an `uploads/` folder. The legacy upload decoder drops invalid bytes. The npm `api:check` script rewrites `openapi.json` before checking it. The landing page promises the file never leaves the browser, which is false. The analysis page labels a count of likely/unlikely results "Deterministic results". The README is one line and `objectives.md` describes endpoints that were never built.
- **Scientific content of the original catalog.** Still uncorrected and relevant because it becomes the manual catalog: eye-colour direction reversed; bitter-taste direction reversed for forward-strand homozygotes; lactose alleles written in reverse-strand notation so real uploads never match; odds ratios and scores without provenance; three wrong citations. These are also excellent thesis material, because they show that manual curation is not automatically correct.

**Answers to the investigation questions.**

- **What survives unchanged.** Every page, component, style, route and filter of the original UI, including the search modal, teaser and trait cards, disclosure panels, stat pills, tooltips, the Simple/Technical toggle and the rsID explorer. Field names that keep their meaning survive too: id, name, category, description, simple_summary, technical_summary, keywords, evidence_level, sources with name, url, reference and notes, the three explanation layers, practical_takeaway, research_spotlight, mental_model, model_limit_summary, and the result headline, tooltip and summary. What goes: confidence percentages, score, weight, odds ratio, priority, genotype score, and the "Deterministic results" pill. Their slots are reused for an evidence note, a markers-found count and an outcome tone.
- **A UI for the pipeline.** Yes, but small: one curator page inside the same React app, enabled only when the backend runs with a curator flag. It lists drafts, previews a draft with the very components the public trait page uses, lets you edit each text slot, and has one approve button. The research run itself stays a CLI command. This gives you thesis screenshots of the process and makes review faster than editing JSON by hand.
- **Is it overcomplicated?** Yes. Each piece of the Stage 3 and 4 machinery is defensible in isolation, but together they are several times more than a single-curator bachelor's project needs, and they make the approve-then-use flow impossible to explain in a thesis chapter. Collapse to entry-level approval with one content hash per trait. Traceability, a verified catalog and human approval all survive, as shown below. If you want to keep a per-item decision log for the thesis narrative, keep only that log and still drop the candidate, manifest, checksum and release-set layers; I recommend the full collapse.
- **Should the schema and API change?** Yes. One trait-entry schema that contains all presentation slots, and API responses shaped like the ones the original pages read. Where meaning is unchanged, keep the field name; where it changed, rename rather than overload.
- **Simplified outcomes without misrepresentation.** Each trait publishes a small decision table from genotype to an outcome key, and each outcome has reviewed wording plus a tone of likely, less likely or uncertain. The wording always says "in the included research". A global note states that every result is an association, not a certainty. No numbers are shown that were not measured.
- **Single-study and contradictory findings.** Every finding in an entry carries a support flag: supports, contradicts or context. From the counts the pipeline writes an evidence note such as "Reported in one included study" or "Two included studies disagree", which the card tooltip and the research spotlight show. Contradictions are listed, never averaged.
- **Seven parsers.** Route every upload through the existing format detector and parser registry, preserve the raw genotype in all parsers, and confirm the genome build by comparing the file's position for a marker with the two placements stored in the catalog instead of trusting headers. 23andMe and AncestryDNA document forward-strand GRCh37 reporting; MyHeritage, FamilyTreeDNA and LivingDNA ship Build 37 files according to provider or community documentation, and their strand convention must be checked against one real file each in Stage 4; GEDmatch files are re-exports of these. The UI states the assumption. VCF alleles are forward by definition; support is restricted to single-sample SNVs with explicit missing calls.
- **Text generation tone and length.** The original prose is the style target and is good enough as a style: short, warm, concrete, with a caveat in every section. It is not good enough as scientific ground truth, for the reasons listed above. Generation is slot-based with length targets taken from the original content, and every paragraph must cite finding IDs.
- **Local LLM.** Feasible on this machine but CPU-bound. Ollama's Intel GPU support on Windows is still inconsistent in public reports, so plan for CPU inference: a 4B to 8B instruct model at 4-bit quantization with structured JSON output, roughly two to six minutes per trait draft, to be measured in Stage 2. Templates stay as the fallback. The adapter should speak the OpenAI-compatible chat API that Ollama exposes, so a hosted model can be swapped in with a base URL change if local quality is not enough. No DNA data ever reaches the model, only published text, so this choice is about cost and quality, not privacy.
- **rsID catalog from published traits.** Yes. Derive it at startup from the markers of approved entries, grouping genotype meanings by trait. The pipeline therefore has to draft marker-level text too.
- **Stage 5 hash inconsistency.** Strip the final byte of the five response files, add an `exclude` for `curation/examples` and `data/releases` to the end-of-file-fixer hook in the pre-commit config, and let the existing replay check confirm. No replacement acquisition is needed.

## Architecture

**One flow, two catalogs, one schema.**

```text
trait name
  | research   -> curation/runs/<run_id>/   saved API responses, abstracts, RefSNP placements, hashes
  | draft      -> curation/drafts/<trait_id>.json   complete entry, review.status = draft
  | review     -> curator page or IDE: edit slots, then approve (writes review.approved_sha256)
  | approve    -> data/catalog/pipeline/<trait_id>.json
                  data/catalog/manual/<trait_id>.json   hand-written, same schema, same approval
FastAPI start  -> load both folders, verify hashes, build trait / rsID / search indexes
React header   -> catalog switch, sent as ?catalog=manual|pipeline on every request
DNA upload     -> detect format -> parser -> variants -> marker match -> decision table -> outcome + texts
```

**The trait entry schema.** One JSON file per trait, validated by one Pydantic module that replaces the three model generations.

| Block | Contents |
| --- | --- |
| identity | id, name, category, keywords, evidence_level with a one-line rationale |
| texts | description, simple_summary, technical_summary, model_limit_summary, layers simple / genetic / technical as title-body sections, practical_takeaway, research_spotlight |
| markers | rsid, gene, plain-English summary, placements for GRCh37 and GRCh38, forward alleles, genotype_meanings with meaning and effect text, finding references |
| interpretation | strategy decision_table or educational; primary marker; rules mapping genotype to outcome key; outcomes keyed by name with tone, label, headline, headline_tooltip, card_tooltip, outcome_summary; one unavailable outcome |
| evidence | sources with name, url, reference, notes, DOI or PMID; findings with statement, locator, rsid, allele, phenotype, population, support flag |
| limitations | list of reviewed sentences |
| provenance | method manual or pipeline, run_id, generator model and prompt version, drafted_at |
| review | status, reviewer, approved_at, approved_sha256 over every block above |

The `mental_model` sections of the original content become the genetic layer, which gives the Simple, Genetic and Technical toggle the user interface already half supports.

**Evaluator.** For each marker the uploaded file yields one status: found, missing, no call, partial, conflicting, unsupported or build mismatch. The outcome comes from the primary marker's genotype row. Secondary markers are reported as agreeing or disagreeing context and never vote. Missing primary marker gives the unavailable outcome. Four of the five original traits are single-marker tables with three rows; lactose uses rs4988235 as primary and rs182549 as context. No scores, no confidence percentages, no odds ratios. This keeps the whole evaluator under about 150 lines and explainable in one thesis figure.

**Approval.** Approving an entry computes a SHA-256 over the canonical JSON of everything except the review block and stores it there. The loader accepts an entry only if status is approved and the hash matches. Editing an approved file therefore silently demotes it to draft, which the curator page shows as "needs re-approval". Drafts live outside the catalog folders and can never load. This is the whole publication mechanism.

**Two catalogs and the switch.** Two folders under `data/catalog/`. The loader reads both at startup into two in-memory indexes. Every route takes `catalog=manual|pipeline`, default pipeline. The React session context stores the choice; the header shows a two-option toggle next to the navigation. Both catalogs use the same schema, evaluator and UI, so the thesis comparison is apples to apples.

**API.** The seven existing routes keep their paths and gain the catalog parameter. Response shapes follow the original frontend types with the replacements listed in the diagnosis. Curator routes live under `/curator/` and are mounted only when `WHOAMI_CURATOR=1`: list drafts, get draft, save draft, approve draft, and optionally run research synchronously for small traits. Contract generation from FastAPI to `openapi.json` to TypeScript stays, with the check script made read-only.

**Pipeline.** Seven steps, each a function in one module of its own.

1. Search: the existing GWAS Catalog and Europe PMC acquisition, plus a per-trait seed file of PMIDs and rsIDs, because GWAS Catalog alone misses classic single-gene traits such as rs671 and rs4988235.
2. Fetch: abstracts from the search response and open-access full text from Europe PMC for at most a handful of papers, saved with hashes as today.
3. Resolve markers: NCBI RefSNP API for placements on both builds, forward alleles and gene; this is what makes rules executable without hand-typing coordinates.
4. Extract findings: structured fields where the source is structured, otherwise an LLM pass that must quote the passage and return a locator.
5. Draft the entry: one LLM call with a JSON schema that mirrors the trait-entry texts, markers and outcomes, with the original catalog's measured lengths as targets; templates when the model is unavailable or invalid.
6. Check automatically: allele letters must belong to the RefSNP allele set, with a reverse-strand warning when the complement matches; every text slot must cite finding IDs; decision table must be complete; lengths within targets.
7. Save the draft and the run folder; record wall-clock and model time.

**Length targets for generated text**, taken from the original content.

| Slot | Words |
| --- | ---: |
| description | 11 to 18 |
| simple_summary | 11 to 15 |
| technical_summary | 22 to 24 |
| explanation section | 33 to 53 |
| result headline | 8 to 11 |
| result tooltip | 17 to 33 |
| outcome summary | 17 to 26 |

**Keep, change, remove.**

| Area | Decision |
| --- | --- |
| Seven parsers, format detector, parser tests and samples | Keep; add raw genotype preservation and provider profiles |
| Original React pages, components, styles, hooks | Keep; small field renames and three pill replacements |
| Stage 5 acquisition and extraction | Keep; simplify replay, add seeds, abstracts, full text, RefSNP |
| Strict compatibility semantics from Stage 6 | Keep the logic; generalize from 23andMe-only to the registry |
| ExplanationText kinds, Observation fields, placement model | Reuse inside the new schema |
| Legacy engine, v2 models, trait_service, data/traits.json loader | Remove after the manual catalog is migrated |
| Four-scope review, revisions, decision log, candidate, manifest, approval, checksums, release sets | Remove; replaced by entry-level hash approval |
| Preview renderer, verification cases module | Remove; the curator page is the preview and evaluator tests replace case files |
| docs/audits, curation stage notes, synthetic examples, legacy archive, fictional releases | Remove at the end; keep the thesis copy outside the repo |

**Repository after cleanup.**

```text
backend/
  main.py  routes/{traits,analyze,rsids,search,curator}.py
  models/{trait,api}.py
  services/{catalog,evaluator,ingest,parsers/,research/,drafting/,curator}.py
  tests/
curation/  seeds.json  prompts/  runs/  drafts/  effort.csv
data/catalog/{manual,pipeline}/<trait>.json
frontend/  unchanged layout plus pages/CuratorPage.tsx
README.md  ARCHITECTURE.md
```

## Roadmap

| Stage | Scope | Depends on | Rough effort |
| --- | --- | --- | --- |
| 1 | Contract and vertical slice: schema, loader, evaluator, API, original UI compiling, one manual trait | none | 5 to 7 days |
| 2 | Pipeline v2: trait name to complete draft entry with LLM and templates | 1 | 6 to 9 days |
| 3 | Curator workflow, approval, catalog switch, rsID and search indexes | 1, 2 | 4 to 6 days |
| 4 | Seven DNA formats through the public app | 1 | 4 to 6 days, parallel with 2 and 3 |
| 5 | Both catalogs filled and the thesis experiment | 2, 3, 4 | mostly your curation time |
| 6 | Cleanup and documentation | 5 | 2 to 3 days |

Effort assumes one developer plus agent help and excludes literature reading.

**Stage 1: contract and vertical slice.**

- Goal: the original UI renders end to end against the new contract with one real trait, alcohol flush, from a hand-written manual entry.
- Deliverables: the trait-entry model; a loader that reads the two catalog folders and verifies approval hashes; the decision-table evaluator; API projections for the seven routes with the catalog parameter; the frontend type aliases and the small component edits; the manual alcohol-flush entry migrated from the original catalog with the audit corrections applied; the Stage 5 fixture byte fix and pre-commit exclusion; `tsc -b` added to the build script.
- Reuse: 23andMe ingestion and the match function from Stage 6; the placement and observation fields; the explanation kind vocabulary; all React components; the filter utilities; the Stage 7 HTTP test style.
- Changes: replace the confidence pill with an evidence note, the score pill with markers found, remove the Deterministic-results pill, make source links read the new source fields, strip odds ratio, weight and genotype score from the marker card, and relabel the Simple/Technical toggle to three layers.
- Tests: schema round-trip and rejection tests; evaluator tests for every genotype and every unavailable reason of the alcohol entry; HTTP tests for all seven routes against the manual folder; typecheck, lint and build in CI.
- Acceptance: zero TypeScript errors; uploading the Stage 6 fixture with an added rs671 row shows the reviewed outcome wording on the analysis and trait pages; catalog, detail, rsID list, rsID detail and search show alcohol flush; the backend suite is green with the fixture fix.
- Sequencing: main agent only. This is the integration spine and every later stage depends on its field names.

**Stage 2: pipeline v2.**

- Goal: `research "Lactose digestion ability"` produces a draft entry that validates, previews in the UI and is mostly right before a human touches it.
- Deliverables: seed file format; marker resolver against RefSNP with cached responses; abstract and open-access full-text fetch with the existing hashing; LLM adapter with Ollama default and OpenAI-compatible fallback; prompt and JSON schema files under version control; template drafter as fallback; the drafting orchestrator with the automatic checks; run folder with timing.
- Reuse: acquisition, extraction and replay from Stage 5; the source registry; the evidence location and finding fields.
- Changes: extraction gains an LLM-assisted finding step for abstracts and full text with mandatory quoted passages; drafting is replaced entirely; replay keeps hash verification but drops the proposal-directory choreography.
- Tests: offline fixtures for RefSNP, Europe PMC and GWAS responses; drafts must validate; a test that a literature allele not in the RefSNP set raises the reverse-strand warning; template fallback when the model endpoint is down; replay determinism of the non-LLM steps; the LLM step is tested with a recorded response.
- Acceptance: for alcohol flush and lactose the draft contains the right rsIDs with both placements and forward alleles, a complete decision table, texts within the length targets, and a finding citation on every paragraph; run time under ten minutes locally; failures are recorded in the run, not hidden.
- Sequencing: main agent writes the orchestrator and the schema for prompts first. Then three subagents in parallel: marker resolver, LLM adapter plus prompts plus templates, acquisition extension. Main agent integrates and runs the two real traits.

**Stage 3: curator workflow, approval and catalog switch.**

- Goal: review, edit and approve from a page; an approved entry appears in the app; the header switch flips between the manual and pipeline catalogs; rsID catalog and search are derived from approved entries.
- Deliverables: curator routes behind the flag; CLI `approve` and `diff` commands for the terminal path; the curator page with draft list, preview built from the public components, a text area per slot, finding list with source links, and approve; the header toggle wired through the session context; index builders for rsIDs and search.
- Reuse: the trait detail and analysis components, the global search modal and filters, the legacy search text-matching logic as a template.
- Tests: approval hash tests including tamper detection; HTTP tests for curator routes on and off; index tests with two entries sharing a marker; frontend typecheck.
- Acceptance: approve a draft on the page, restart, it is listed in the pipeline catalog and absent from manual; switching catalogs changes every page; editing an approved file demotes it with a visible warning; rsID detail groups meanings by trait; search finds traits by keyword, gene and rsID.
- Sequencing: main agent fixes the curator API contract first, then two subagents in parallel: backend curator endpoints and CLI, and the React curator page and toggle. A third subagent can build the indexes. Main agent integrates.

**Stage 4: seven DNA formats.**

- Goal: files from all seven families upload, parse and produce interpreted outcomes where the markers are compatible.
- Deliverables: raw genotype preserved in every parser; a single ingest function over the parser registry; a provider profile table with documented build and strand assumptions; build confirmation by position against both placements; VCF subset handling with explicit missing calls, single sample, SNVs only; upload diagnostics shown on the analysis page: format detected, rows read, markers found; integration fixtures per format that contain the five traits' markers.
- Reuse: the seven parsers, the detector, the sample files and their tests; the Stage 6 status vocabulary.
- Changes: drop the 23andMe-only guard; fix quoted-CSV and extra-column handling in the shared splitter; replace header-trust with position confirmation.
- Tests: for every format, a fixture that yields evaluated outcomes, plus no-call, partial, conflicting duplicate and wrong-build cases; property test that AG and GA give the same result.
- Acceptance: seven representative uploads through HTTP give the expected outcomes for the manual catalog; unusable observations are withheld with a specific reason; a GRCh38 file is recognized by position without a header.
- Sequencing: main agent writes the generalized ingest and the profile table first. Then three subagents in parallel: 23andMe, AncestryDNA and MyHeritage; FamilyTreeDNA, LivingDNA and GEDmatch; VCF. Can run alongside Stages 2 and 3 because it touches different files.

**Stage 5: catalog content and thesis experiment.**

- Goal: both catalogs populated and the comparison measured.
- Manual catalog: you write the five original traits by hand in the new schema, correcting the known scientific errors and reusing the original prose where it is right. Record your time per trait.
- Pipeline catalog: run the pipeline on the same five traits, review and approve, record first-pass output, edits and time.
- Measured comparison: choose two or three new traits in advance, curate each both ways in alternating order, and record everything the same way.
- Tooling from agents: an effort CSV template, a diff script that counts changed slots between a first-pass draft and the approved entry, and a report script that tabulates time, changed fields, citation accuracy, allele correctness and the agreement of outcomes between the two catalogs for the same fixture files.
- Acceptance: both catalogs load; the switch demo works for every original trait; the report reproduces from saved runs.

**Stage 6: cleanup and documentation.**

- Delete the legacy engine and models, the Stage 3 and 4 workflow modules and their tests, the synthetic examples, fictional releases, legacy archive, audit documents and stage notes. Move the thesis-relevant documents out of the repository first.
- Write a README that runs the app in five commands and an ARCHITECTURE page with the flow diagram, the schema table, the evaluator rules and the approval mechanism.
- Final acceptance: backend suite, ruff, mypy, typecheck, lint and build all green; no file without a stated purpose.
- Sequencing: main agent only. Deletions are easy to get wrong in parallel.

**Parallel versus sequential, in one view.**

| Work | Who |
| --- | --- |
| Schema, loader, evaluator, API shapes, frontend contract edits, all integration and all deletions | Main agent, sequential |
| Marker resolver, LLM adapter and prompts, acquisition extension | Three subagents after the Stage 2 orchestrator exists |
| Curator endpoints and CLI, curator page and toggle, indexes | Three subagents after the Stage 3 contract exists |
| Provider groups for the seven formats | Three subagents after the generalized ingest exists |
| Effort CSV, diff script, report script | One subagent during Stage 5 |
| Manual catalog authoring and scientific review | You, never an agent, or the comparison is invalid |

**Thesis measurement.** Measure first-pass quality and reviewed quality separately. Per trait and method record active minutes by phase, number of slots changed, number of findings rejected, citation accuracy with correct locator, allele and strand correctness, phenotype fidelity, and a one-to-five readability score per slot given blind to method. Add one downstream measure: for the fixture DNA files, do the two catalogs produce the same outcome for the same trait, and where not, why. State the limitations plainly: one curator, familiarity with the five original traits, no blinding except on the readability score. Pre-register the new traits and the order before running.

**Main risks and how to handle them.**

| Risk | Handling |
| --- | --- |
| Allele orientation errors, especially palindromic sites such as rs713598 | Store forward alleles from RefSNP; automatic complement warning; all providers report forward strand, stated in the UI as an assumption |
| GWAS Catalog misses the classic single-gene traits | Seed file with PMIDs and rsIDs per trait; Europe PMC search by rsID as well as trait name |
| LLM invents citations or overstates | Schema forces finding IDs per paragraph; checker rejects unknown IDs; wording templates for headlines; human approval remains mandatory |
| Local model too slow or too weak | Measure in Stage 2 on two traits; keep templates; OpenAI-compatible adapter allows a hosted model |
| Population applicability overstated | Every finding carries the study population; the evidence note and limitations say where the association was studied |
| Deleting Stage 3 and 4 code breaks hidden dependencies | Delete in Stage 6 only, after the new path is covered by tests; the hash loader never imports the old modules |
| Scope creep from the earlier roadmaps | Treat docs 01 to 08 as history; each stage above has an acceptance line, nothing else is in scope |
| Running out of time | Stages 1 to 3 give a defensible thesis on their own; Stage 4 can ship with fewer than seven formats finished if the capability table is honest |

**Verification notes.** All checks for this document ran on copies of the repository in a scratchpad; no project file was changed. The checkout has no git history, so the commit and blobs cited by the audit documents and the reverted Stage 8 frontend could not be inspected. Provider strand conventions for MyHeritage, FamilyTreeDNA and LivingDNA rest on documentation rather than real files.

**Sources consulted for provider conventions and local inference.**

- [Ancestry: Downloading DNA Data](https://help-redir.ancestry.com/hc/en-ca/articles/53933317283603-Downloading-DNA-Data)
- [FamilyTreeDNA: download raw data page](https://www.familytreedna.com/learn/user-guide/family-finder-myftdna/download-raw-data-page)
- [Living DNA: uploading your data](https://livingdna.com/blog/uploading-your-data-to-living-dna)
- [Behold Genealogy on provider builds](https://beholdgenealogy.com/blog/?p=2700)
- [Intel Arc GPUs for local AI](https://insiderllm.com/guides/intel-arc-local-ai/)
- [Ollama on Windows 2026 install guide](https://vucense.com/dev-corner/ollama-on-windows-2026-install-guide/)
