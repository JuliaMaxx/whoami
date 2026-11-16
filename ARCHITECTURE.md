# Architecture

One flow, two catalogs, one schema.

```text
trait name
  | research   -> curation/runs/<run_id>/        saved API responses, RefSNP records, timing
  | draft      -> curation/drafts/<trait_id>.json complete entry, review.status = draft
  | review     -> curator page or editor: edit slots, then approve (writes review.approved_sha256)
  | approve    -> data/catalog/pipeline/<trait_id>.json
                  data/catalog/manual/<trait_id>.json   hand-written, same schema, same approval
FastAPI start  -> load both folders, verify hashes, derive the trait, rsID and search indexes
React header   -> catalog switch, sent as ?catalog=manual|pipeline on every request
DNA upload     -> detect format -> parser -> raw calls per rsID -> observe markers
                  -> decision table -> outcome wording + marker trace
```

## Folders

```text
backend/main.py                 app factory; curator routes only with WHOAMI_CURATOR=1
backend/models/trait.py         the trait entry schema, canonical hash, approve()
backend/models/api.py           response models of the public and curator routes
backend/routes/                 traits, analyze, rsids, search, curator
backend/services/catalog.py     loader (approved + unedited only), projections, indexes, search
backend/services/ingest.py      provider profiles, read_upload, call classification, observe
backend/services/parsers/       one parser per provider plus shared helpers
backend/services/evaluator.py   decision table evaluation, marker trace, explanations
backend/services/research/      pipeline: seeds, acquire, refsnp, findings, drafters, checks, run
backend/services/curator.py     list, read, save, check, approve entries; terminal commands
backend/services/experiment/    slot diff and report for the thesis comparison
backend/tests/                  unit and integration tests, DNA sample files, API fixtures
frontend/src/pages/             Landing, Analysis, TraitAnalysis, TraitCatalog, TraitDetail,
                                RsidCatalog, RsidDetail, Curator
frontend/src/components/        shared UI; TraitDetailView is the public rendering reused by
                                the curator preview
data/catalog/{manual,pipeline}/ served entries
curation/seeds.json             human starting points per trait
curation/prompts/               system and user prompts, JSON schema, README
curation/drafts/                working copies of pipeline drafts
curation/runs/                  one folder per run (gitignored)
curation/cache/refsnp/          cached RefSNP records (gitignored)
curation/cache/llm/             cached model replies by request hash (gitignored)
curation/EXPERIMENT.md          thesis protocol; effort.csv and readability.csv templates
```

## The trait entry schema

One JSON file per trait, validated by `backend/models/trait.py`.

| Block | Contents |
| --- | --- |
| identity | `id`, `name`, `category`, `keywords`, `evidence_level`, `evidence_rationale` |
| `texts` | `description`, `simple_summary`, `technical_summary`, `model_limit_summary`, `layers.simple/genetic/technical`, `practical_takeaway`, `research_spotlight`; every section has a title, a body and the finding ids it rests on |
| `markers` | per rsID: gene, summary, the two studied forward-strand alleles, placements for GRCh37 and GRCh38, a meaning for each of the three genotypes, finding ids |
| `interpretation` | a decision table (primary marker, genotype to outcome rules, outcomes with tone, label, headline, tooltips and summary, plus the `unavailable` outcome) or an educational entry with one `educational` outcome |
| `evidence` | sources (name, url, reference, notes, DOI, PMID) and findings (statement, locator, support, rsid, allele, phenotype, population, verbatim quote) |
| `limitations` | plain sentences shown under "Limits of this trait" |
| `provenance` | `manual` or `pipeline`, run id, generator, prompt version, drafting time, notes |
| `review` | `draft` or `approved`, reviewer, time, `approved_sha256` |

Validation rejects incomplete decision tables, unknown finding ids, alleles
outside the marker pair, duplicate placements per build and genotypes that are
not two of A, C, G and T. Genotypes are stored with their letters sorted, so
AG and GA are the same call.

## Approval

`approve()` computes a SHA-256 over the canonical JSON of every block except
`review` (sorted keys, no whitespace, fields at their default omitted) and
stores it in the review block. The loader serves an entry only when the status
is `approved` and the stored hash equals the hash of the file as it is now.
Editing an approved file therefore demotes it to a draft; the curator page
shows it as "needs re-approval". Catalogs are read at start and reloaded after
each curator save or approval, so an edit made outside the curator takes
effect at the next start. Saving through the curator keeps the old
review block, so a saved catalog entry reads "edited" and is withdrawn from the
served catalog at once. Drafts live outside the catalog folders and can never
load. A manual entry is approved into `manual/` only and a pipeline entry into
`pipeline/` only, and the loader skips a file whose provenance method does not
match its folder. Replacing another approved file in the target folder needs
an explicit overwrite. Save and approve carry the `content_sha256` the curator
opened and are refused when the file changed on disk since. This is the whole
publication mechanism.

## Ingest

`read_upload` detects the provider, parses through its profile and keeps the
provider's literal call per rsID. Each profile documents the provider's build
and strand assumptions; neither is trusted:

| Provider | Documented build | Strand | Notes |
| --- | --- | --- | --- |
| 23andMe | GRCh37 (header) | plus | `--` no-call, D/I indels |
| AncestryDNA | GRCh37 (header) | forward | two allele columns, `0` missing allele, 23/24/25/26 for X/Y/XY/MT |
| MyHeritage | GRCh37 | forward | quoted CSV, `--` no-call |
| FamilyTreeDNA | GRCh37 | forward | `RSID,CHROMOSOME,POSITION,RESULT` |
| Living DNA | GRCh37 (header) | forward | `--` no-call |
| GEDmatch | GRCh37 assumed | forward | empty field or `--` no-call |
| VCF | `##reference` when present | forward (REF/ALT) | one sample, SNVs only, `./.` explicit no-call; an absent site is missing, not reference; every ID of a `rs1;rs2` row is read; a REF outside the marker's pair withholds the call |

`observe` gives each marker one status: `found`, `missing`, `no_call`,
`partial`, `conflicting`, `unsupported` or `build_mismatch`. The genome build
is confirmed by comparing the file's position with the marker's GRCh37 and
GRCh38 placements; a declared build that disagrees with the position withholds
the call. A malformed duplicate row makes its rsID unusable even when a clean
row exists; reverse-strand files, non-autosomal markers, calls outside the
studied allele pair and anything that is not a two-letter SNV call are
withheld with a specific reason. Only a file that declares the reverse (minus)
strand is withheld for its strand; a header that names no strand, or an
unknown one, falls back to the provider's documented forward strand, which the
pages state. Uploads are limited to 64 MB, decoded as strict UTF-8 and never
stored.

## Evaluator

The outcome of a decision-table entry is the row of the primary marker's
genotype. Context markers are reported as agreeing or disagreeing with that
outcome and never vote. A primary marker that could not be read gives the
`unavailable` outcome. Educational entries show their markers without deriving
an outcome. No scores, confidence percentages or odds ratios exist anywhere;
the evidence pill carries a sentence counting the included studies that
support or contradict the association.

## Catalogs, routes and indexes

Both catalog folders are read once at start. Every public route takes
`catalog=manual|pipeline` (default `pipeline`):

| Route | Returns |
| --- | --- |
| `GET /traits/` | catalog summaries with search terms |
| `GET /traits/{id}` | the full trait page |
| `POST /traits/{id}/evaluate` | the trait evaluated against an upload, with the marker trace and how the file was read |
| `POST /analyze/` | how the file was read plus every trait's outcome card |
| `GET /rsids/`, `GET /rsids/{rsid}` | the rsID catalog derived from approved entries; meanings grouped per trait |
| `GET /search/` | traits and rsIDs by keyword, gene and rsID |

With `WHOAMI_CURATOR=1` the app also mounts `/curator/status`,
`/curator/entries`, `/curator/entries/{location}/{trait_id}` (GET, PUT),
`/curator/entries/{location}/{trait_id}/approve` and `/curator/research`.
Approval reloads the served catalog in place. `frontend/openapi.json` holds
the full contract and `npm run api:generate` regenerates the TypeScript types.

## Research pipeline

`backend/services/research/run.py` runs these steps and records each one with
its time in `run.json`; a failed step is recorded, and the run continues
where it can:

1. `seeds`: the trait's seed (markers, PMIDs, ontology terms) or a bare seed.
2. `acquire`: seed papers from Europe PMC (abstracts, full text for open
   access), GWAS Catalog ontology terms, associations, studies and papers,
   then title/abstract searches by name, synonyms and seed rsIDs. Every
   response is saved byte for byte with its SHA-256; at most 40 requests.
3. `resolve`: each candidate marker against RefSNP (cached): gene, reference
   and alternate alleles ordered by frequency, GRCh37 and GRCh38 positions.
4. `findings`: deterministic findings from the marker records and from GWAS
   rows (a row supports the trait only when its own reported trait matches the
   trait name or a synonym). With a model, findings are read from the seed
   papers and at most five more whose title or abstract names an rsID (first)
   or a gene with a word of variation; other papers are never sent. Each
   finding needs a verbatim quote of at least eight words (quotation marks of
   any kind compare equal). A "supports" or "contradicts" finding stays one
   only when it names a listed marker, its quote names that marker or gene and
   states its phenotype, and the phenotype is the trait; otherwise it is
   context, so the evidence note counts studies of the trait only. A
   supporting finding keeps its allele only when the quote names that allele
   ("A allele", "-13910T", "G>A", a homozygous "A/A genotype", or a name from
   the seed's `allele_aliases`). The locator is where the quote was found,
   never the model's claim.
5. `studied_alleles`: the reference allele plus the allele named by a
   supporting finding; a complement of the common alternate is treated as a
   reverse-strand report, A/T and C/G sites always warn, and an allele not at
   the site falls back to the reference and the most frequent alternate.
6. `draft`: the plan (strategy, primary marker, counted allele, rules and
   tones) comes from `templates.plan_entry`. A finding sets the direction only
   when its phenotype has the trait name's own polarity ("lactose
   intolerance" never sets the direction of "lactose digestion ability") and
   every word of speed or amount in it ("slow", "rapid", "high") is part of the
   name, a synonym or a seed `phenotype_terms` phrase ("slow caffeine
   metabolism" never sets the direction of "caffeine processing speed");
   without one the entry is educational, and the run says per marker which
   finding came closest and which rule it missed. The model drafter writes only texts
   and meanings, any departure from the plan is rejected, and it is retried
   once; otherwise the template drafter. A model text that breaks a wording
   check is replaced by the template's text for that slot. Markers, sources
   and findings are never written by a model. The template drafter writes one
   section per layer from the findings for the entry's markers that support or
   contradict; other findings stay in the evidence list.
7. `checks`: alleles within the RefSNP set with the reference allele studied,
   every paragraph and outcome cites a finding, the primary marker has a
   supporting finding with an allele, outcome wording says "in the included
   research", no numbers or number words, percentages, odds or risk scores in
   outcomes, summaries or genotype meanings and effects, length targets,
   verbatim quotes, and supporting findings that point to different alleles
   (`effect_allele_conflict`); reverse-strand and palindromic pairs, section
   numbers no cited finding states, a counted allele that rests only on model
   findings (`direction_from_model`) or is the reference allele warn.

A run has no deadline unless `--deadline` sets one; the model client
streams and fails a call only when its first output takes longer than
`WHOAMI_LLM_FIRST_TOKEN_TIMEOUT` seconds or a later gap longer than
`WHOAMI_LLM_TIMEOUT` seconds. Ollama is called on `/api/chat` with the reply's schema as `format`;
each call's token counts and speed are recorded in `run.json`
(`llm.exchanges`). Model replies are cached by the SHA-256 of the request in
`curation/cache/llm/`. Each run folder also holds `inputs.json`: the seed,
the limit and every response (Europe PMC, GWAS Catalog and RefSNP) with its
URL and SHA-256. `python -m backend.services.research replay <run_dir>`
verifies every hash, serves the saved responses by URL, re-runs the non-model
steps and compares the result with the run's `draft.json`;
`python -m backend.services.research resume <run_dir>` does the same with the
model on, so only the model calls that never finished are made, and takes over
the seed's current `phenotype_terms` and `allele_aliases`.

## Thesis experiment

`backend/services/experiment` flattens every text slot of an entry to a stable
path (paragraphs keyed by title), counts the slots changed between a
first-pass draft and the approved entry for both methods, measures citation
accuracy (first-pass findings kept with the same source, locator and quote)
and allele correctness per marker, and renders a report from the effort and
readability CSVs, the saved runs and the outcome agreement of both catalogs on
the DNA sample files. Agreement compares meaning (the outcome's tone, or
unavailable / educational, and the primary marker's reading), not outcome key
names.

## Environment variables

| Variable | Meaning |
| --- | --- |
| `WHOAMI_CURATOR` | `1` mounts the curator routes |
| `WHOAMI_CATALOG_ROOT` | another catalog folder (tests, experiments) |
| `WHOAMI_DRAFTS_DIR` | another drafts folder |
| `WHOAMI_RUNS_DIR`, `WHOAMI_REFSNP_CACHE` | another run-record folder and RefSNP cache for the curator routes, checks and CLI |
| `WHOAMI_LLM_BASE_URL`, `WHOAMI_LLM_MODEL`, `WHOAMI_LLM_API_KEY` | the model endpoint; Ollama at `http://127.0.0.1:11434/v1` by default (native `/api/chat`), any other URL as OpenAI-compatible |
| `WHOAMI_LLM_FIRST_TOKEN_TIMEOUT`, `WHOAMI_LLM_TIMEOUT` | seconds for a call's first output (default 1800) and between later output (default 300) |
| `WHOAMI_LLM_NUM_CTX`, `WHOAMI_LLM_API` | Ollama's context window (default 8192); `ollama` or `openai` when the port does not tell |
| `VITE_API_URL`, `VITE_DEFAULT_CATALOG` | frontend API base and default catalog |

## Known limits

Markers are autosomal only (the schema places chromosomes 1 to 22). All
providers are assumed to report the forward strand; the pages say so. The
model path needs a local or hosted endpoint; without one the template drafter
produces educational entries for traits the GWAS Catalog does not cover, and
the curator fills in the allele direction from the included papers.
