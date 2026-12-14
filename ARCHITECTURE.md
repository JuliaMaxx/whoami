# Architecture

One flow, two catalogs, one schema.

```text
trait name
  | research   -> curation/runs/<run_id>/        saved API responses, RefSNP records, timing
  | draft      -> curation/drafts/<method>/<trait_id>.json complete entry, review.status = draft
                  (a manual draft is written in the curator, field by field, and may be half-written)
  | review     -> curator page: edit slots, link fields to sources, then approve (writes review.approved_sha256)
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
backend/models/trait.py         the trait entry schema, field paths and links, canonical hash, approve()
backend/models/draft.py         a manual draft's shape while half-written, its readable "missing" list
backend/models/api.py           response models of the public and curator routes
backend/routes/                 traits, analyze, rsids, search, curator
backend/services/catalog.py     loader (approved + unedited only), projections, indexes, search
backend/services/ingest.py      provider profiles, read_upload, call classification, observe
backend/services/parsers/       one parser per provider plus shared helpers
backend/services/evaluator.py   decision table evaluation, marker trace, explanations
backend/services/research/      pipeline: seeds, acquire, refsnp, findings, drafters, checks, run
backend/services/curator.py     list, read, save, check, approve, delete entries, manual drafts,
                                first pass, run status; terminal commands
backend/services/preview.py     an entry's public pages, every result from a fake upload
backend/services/experiment/    slot diff and report for the thesis comparison
backend/tests/                  unit and integration tests, DNA sample files, API fixtures
frontend/src/pages/             Landing, Analysis, TraitAnalysis, TraitCatalog, TraitDetail,
                                RsidCatalog, RsidDetail, Curator
frontend/src/components/        shared UI; TraitDetailView and TraitAnalysisView are the public
                                renderings reused by the curator preview
data/catalog/{manual,pipeline}/ served entries
curation/seeds.json             human starting points per trait
curation/prompts/               system and user prompts, JSON schema, README
curation/drafts/{manual,pipeline}/ independent working drafts of each method
thesis/first-pass/manual/     the untouched first complete version of each manual entry
curation/runs/                  one folder per run (gitignored)
curation/cache/refsnp/          cached RefSNP records (gitignored)
curation/cache/llm/             cached model replies by request hash (gitignored)
thesis/EXPERIMENT.md          thesis protocol; effort.csv and readability.csv templates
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
| `citations` | optional: a field path (`name`, `texts.layers.simple[0].body`, `markers.rs123.alleles`, `markers.rs123.genotypes.AG.meaning`, `outcomes.fast.headline`, `rules.AG`, `limitations[2]`, ...) mapped to the ids of whole sources or of findings (a place in a source); left out of the file and the hash while empty |
| `provenance` | `manual` or `pipeline`, run id, generator, prompt version, drafting time, notes |
| `review` | `draft` or `approved`, reviewer, time, `approved_sha256` |

Validation rejects incomplete decision tables, unknown finding ids, alleles
outside the marker pair, duplicate placements per build and genotypes that are
not two of A, C, G and T. Genotypes are stored with their letters sorted, so
AG and GA are the same call. Source and finding ids are unique across both
lists, and every link of `citations` must name an existing field and id: a
stale path is an error, never dropped. The curator editor moves the links
when sections or limitations are reordered and renames them with an rsID or
a result key.

A manual draft may be saved half-written as long as it has the entry's shape
(`backend/models/draft.py`): empty texts, short lists, missing alleles or
positions. What the strict model still refuses is listed as readable
"missing" items ("Simple layer needs at least one section"), and approval
needs none left. Pipeline drafts are always complete. The checks warn about
every field of a manual entry that is linked to nothing (`unlinked_field`)
and report how many fields are linked; they never block approval.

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
`/curator/entries/{location}/{trait_id}/approve`, `POST /curator/entries/drafts`
(a new, empty manual draft), `DELETE /curator/entries/drafts/{trait_id}`
(permanent; refused when the file changed since it was opened),
`POST /curator/entries/drafts/{trait_id}/first-pass`, `POST /curator/preview`
(the public pages of an entry, saved or not: the trait page, the catalog card,
every result, and the rsID page of each marker built from the served catalog
with the entry put in), `/curator/research`, the runs
(`/curator/runs?trait_id=`, `/curator/runs/active`, `/curator/runs/{run_id}`,
`.../draft`, `.../redraft`, `.../use`, `.../cancel`), and for building seeds
`/curator/seeds` (GET), `/curator/seeds/{trait_id}` (GET, PUT with the ticked
suggestions) and `/curator/discover` (suggestions only; it writes no seed and
no draft).
Approval reloads the served catalog in place. `frontend/openapi.json` holds
the full contract and `npm run api:generate` regenerates the TypeScript types.

## Research pipeline

`backend/services/research/run.py` runs these steps and records each one with
its time in `run.json`; a failed step is recorded, and the run continues
where it can:

1. `seeds`: the trait's seed (markers, PMIDs, ontology terms) or a bare seed.
2. `acquire`: seed papers from Europe PMC (abstracts, full text for open
   access), then every genome-wide GWAS Catalog row of the declared effect's
   marker (one request by rsID, paged), then one search per seed rsID with a
   trait word in title or abstract (most cited first; trait words are the
   words of four letters or more of the name and synonyms, minus a stop list
   such as "ability", "speed" or "processing", and never a gene symbol) and
   title/abstract searches by the name and its first two synonyms, then GWAS
   Catalog ontology terms, associations (only p < 5e-8, strongest first, at
   most `limit`) and studies, and last the papers of those rows. Every
   response is saved byte for byte with its SHA-256; at most 40 requests.
3. `resolve`: each seed marker, and only those, against RefSNP (cached):
   gene, reference and alternate alleles ordered by frequency, GRCh37 and
   GRCh38 positions. A seed without markers fails before any request: run
   Discover and accept a marker first.
4. `findings`: deterministic findings from the marker records and from GWAS
   rows (a row supports the trait only when its own reported trait matches the
   trait name or a synonym; for the deciding marker's own rows, a GWAS term
   counts too, and only matching rows are kept). The model no longer reads
   papers for findings: the curator declares the effect, and the sentence
   scan below finds supporting sentences by rules alone.
4b. `sentence_findings` (`sentences.py`, no model, also with `--no-llm`):
   every fetched paper is split into sentences; one that names the rsID or a
   declared allele name (a gene alone is not enough), the trait name or a
   trait phrase and exactly one allele, with no negation or no-difference
   wording, must name the allele in its quote and state the trait, and is kept
   when it still supports with an allele. Its locator ends in "(sentence
   scan)"; at most three per paper and ten per run.
4c. `suggestions` (`suggest.py`): seed entries for the curator, each with its
   sentences: markers named next to the trait or leading a significant GWAS
   row (never added without the curator), papers naming a marker and the
   trait, GWAS labels (discovery runs only), direction phrases of the trait
   words, and star-allele names used about the trait (a letter pre-filled only
   when the papers state exactly one). Saved in `run.json`; nothing is
   applied until a curator accepts it. A discovery run (`discover=True`)
   stops here.
5. `studied_alleles`: for the marker of the seed's declared `effect`, the
   reference allele plus the declared allele (a complement of the common
   alternate is treated as a reverse-strand report); every other marker is
   read as the reference and the most frequent alternate. A/T and C/G sites
   always warn, and a declared allele not at the site falls back to the
   reference and the most frequent alternate.
5b. The effect's paper, snippets and evidence level (no model):
   - Paper: the curator's PMID, else the first paper whose title names the
     deciding marker (rsID or gene) and a trait word (the seed's papers
     first, then the others, most cited first); when no title names the
     marker, the first whose title has a trait word and whose abstract names
     the marker. The declared finding then
     says the run picked it, its source note says "Linked automatically by
     its title; ...", and the editor warns the curator to check it
     (`effect_paper_picked`, with the scan's sentence of that paper naming
     the allele, if any). No such paper is an error that blocks approval.
   - Snippets: up to 12 title or text sentences naming the marker (or
     gene) and a trait word, ranked by how much they tell
     (`sentences.snippet_score`: the rsID, mechanism words such as
     "reduces" or "expression", minus study-method openers, statistical-method
     talk ("power to detect", "as an IV", Mendelian randomization) and
     sentences that name only one trait word, plus a little for much-cited
     papers and the effect's paper), at most three per paper. Study-design sentences
     ("We present", "Subjects were genotyped") are skipped. They are kept as
     context findings ("(snippet)") so the texts can cite their papers.
   - Background, for a model draft only (`background.py`): the NCBI Gene
     summary of the marker's gene and of one more gene (a keyword gene the
     snippets name, else one they name twice), and the intro and everyday
     sections of the trait's Wikipedia article, each cut at a whole word.
     Saved with the run's responses; a failed request is a warning.
   - Evidence level: strong when the GWAS Catalog lists a genome-wide
     association of the deciding marker with the trait (its name, a synonym
     or a GWAS term), moderate when two or more fetched papers name the
     marker or its gene and a trait word in title or abstract, limited
     otherwise; the note says which rule applied and names the study or the
     papers. A failed GWAS lookup leaves the papers to decide, with a
     warning. The curator can change the level and the note in the editor.
6. `draft`: the curator states the effect in the seed (`effect`: marker,
   forward-strand allele, a short result per genotype in `results`, each
   with an optional headline, and optionally the PMID it is taken from; its
   marker and paper are always part of the run). An effect without
   `results` (the older `means` and `inheritance`) still loads but is
   refused for drafting. The plan (`templates.plan_entry`) is a decision
   table counting copies of that allele when its marker resolved and the
   allele is on the studied pair; otherwise the entry is educational and the
   run says why. Findings never decide the direction; the declaration becomes
   a supporting finding of its paper (locator "Curator declaration") that the
   outcomes cite first. Two copies are likely and none less likely; one copy
   is likely when its result is that of two copies (dominant), less likely
   when it is that of none (recessive), else uncertain; the reading is
   computed, never stored. Each outcome's label is the curator's result and
   its card tooltip is built in code. Headlines are the curator's, else the
   model's when it is a sentence of four words or more, has no digits and
   names the label (by stem, its words together, no negation before them),
   else "Your result: <label>.". The deciding marker's genotype meanings are built in code from
   the final headlines ("Two copies of the A allele: ...", effect "Fast").
   The model drafter writes the friendly text only (`DraftProse`, in the
   order of the result page: per result the headline tooltip, the outcome
   summary and, when the curator left it blank, the headline; then the
   description, two summaries, a list of sections per layer and a summary
   per marker). Each layer has as many sections as the hand-written alcohol
   entry or one more (3/4/3/3/4 to 4/5/4/4/5), each at least about two
   sentences; Ollama holds the reply to these counts through the schema.
   Its prompt (about 800 words) gives the facts, the results, the effect's
   paper, the snippets, the gene and everyday background and the section
   counts, with no finding ids.
   The strategy, rules, tones, labels, card tooltips, meanings, evidence,
   keywords, limitations, the model limit summary and every citation come
   from the code: sections cite the snippets, results the declaration and
   the GWAS hit. Each model text is checked sentence by sentence
   (`draft.Cleaner`): a sentence with a number (none in result texts,
   headlines and summaries; in a section only numbers a snippet states),
   medical advice, a repeat of an earlier slot, or the wrong direction
   (another result's label, or "intermediate" under a dominant or recessive
   reading) is dropped (a repeat is also the same content words in another
   order); so are the sentences right after it that open by pointing back
   ("This change ...", "It ..."), counted apart as `dropped_dangling`
   because the gap is the pipeline's; and a long text is cut at the last
   whole sentence. A summary or
   result text left empty takes the template's text for that field only; a
   section left empty or very short is left out, and a layer below its
   fewest sections gets the missing ones in one more call (the same prompt
   with a request at its end); a layer with none takes the template's
   section. The slot tally is kept in `run.json` (`tally`). Headlines that fell back are asked
   for once more in one short call (qwen2.5:7b, the model used during
   development, passed one slot in ten,
   nearly all bare-label headlines). A failed rewrite or re-ask is a run
   warning with the server's finish reason ("length": cut off by the token
   allowance). A reply that is not JSON or keeps no slot falls back to the
   template drafter.
   Markers, sources and findings are never written by a model. The template
   drafter writes one section per layer from the findings for the entry's
   markers that support or contradict; other findings stay in the evidence
   list. Without a declared effect the suggestions offer each allele a
   supporting finding names (Discover runs the deterministic findings and
   the sentence scan for this, with no model).
7. `checks`: alleles within the RefSNP set with the reference allele studied,
   every paragraph and outcome cites a finding, no numbers or number words,
   percentages, odds or risk
   scores in outcomes, summaries or genotype meanings and effects (no
   word-count targets), verbatim quotes, an entry without a decision table
   whose marker
   summaries, meanings or effects give a direction ("faster";
   `direction_in_educational`), and for a declared effect: its PMID among the
   entry's sources, or a paper the run picked (`effect_source_missing`), its
   marker resolved and its allele at the site. Reverse-strand and
   palindromic pairs, section numbers no cited finding states, a picked
   paper (`effect_paper_picked`), a supporting finding no text cites
   (`unused_finding`; context findings are background) and a supporting
   finding that names the other allele of the declared marker
   (`effect_disagreement`) warn. Approval reads the effect from the run's
   `inputs.json`.

A run has no deadline unless `--deadline` sets one; the model client
streams and fails a call only when its first output takes longer than
`WHOAMI_LLM_FIRST_TOKEN_TIMEOUT` seconds or a later gap longer than
`WHOAMI_LLM_TIMEOUT` seconds. Ollama is called on `/api/chat` with the reply's schema as `format`;
each call's token counts and speed are recorded in `run.json`
(`llm.exchanges`). Model replies are cached by the SHA-256 of the request in
`curation/cache/llm/`. Each run folder also holds `inputs.json`: the seed,
the limit and every response (Europe PMC, GWAS Catalog, RefSNP and the
background of a model draft) with its URL and SHA-256. Both files are
written once every request is made, before the model drafts, and again at
the end (each through a temporary file), so a run stopped while drafting can
be resumed; `run.json` names the research run it read (`source_run`: its own
id, or for a redraft the original research run's). `python -m backend.services.research replay <run_dir>`
verifies every hash, serves the saved responses by URL, re-runs the non-model
steps and compares the result with the run's `draft.json`;
`python -m backend.services.research resume <run_dir>` does the same with the
model on, so only the model calls that never finished are made, and takes over
the seed's current `phenotype_terms`, `allele_aliases` and `effect`. The API
lets one local model draft at a time (`run.holding_local_model`, held by the
worker thread for the whole run): another local draft or redraft gets 409,
since it would wait in Ollama's queue and the wait would count as drafting
time. Runs started from the command line are
another process and are not seen. `run.RUNNING` maps each run going on in the
API to its kind (research, redraft, discover), trait, model, step and record
as it grows; the curator page polls `/curator/runs/active` to show it. A
cancel sets the run's event, checked before each step, before each request
and on every streamed line of a model reply (closing the stream stops
Ollama); the run is recorded as cancelled, writes no draft and keeps its
saved research. Working drafts are separate:
`curation/drafts/pipeline/<trait_id>.json` and
`curation/drafts/manual/<trait_id>.json`. Existing flat drafts remain readable
in place using their provenance method. Curator draft reads, saves, approvals
and deletions carry a `method` query parameter, and the editor's selection and
cache keys include that method. A run can replace only its pipeline working
draft; the manual counterpart and its first-pass copy are preserved.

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

For the model comparison, every run keeps automatic measures of its draft in
`run.json` (`metrics.py`: sections and words, against the hand-written entry
when there is one; Flesch reading ease and grade; jargon and everyday words
per 100; the share copied from the sources; model time, tokens and the share
of the model on the GPU). `comparison.py` writes blind rating sheets
(`experiment blind <trait_id>`: each model's newest draft and the
hand-written entry as "Version A, B, ..." with a separate key) and one table
of the measures and the ratings of `thesis/model-ratings.csv`
(`experiment models`). Its "Problems" name a trait whose versions read
different inputs: another research run, another declared effect, phenotype
terms or allele names, another prompt version (model drafts only), a model
draft without all of its background text (a request failed), or a model with no measured version
because its run was answered wholly from the reply cache. In the curator, a trait's Runs tab redrafts a saved
run with another model from the same saved research, uses a run's draft as
the trait's draft, and shows two runs side by side.

## Environment variables

| Variable | Meaning |
| --- | --- |
| `WHOAMI_CURATOR` | `1` mounts the curator routes |
| `WHOAMI_CATALOG_ROOT` | another catalog folder (tests, experiments) |
| `WHOAMI_DRAFTS_DIR` | another drafts folder |
| `WHOAMI_SEEDS_PATH` | another seeds file for the curator routes and the `discover`/`accept` commands |
| `WHOAMI_RUNS_DIR`, `WHOAMI_REFSNP_CACHE` | another run-record folder and RefSNP cache for the curator routes, checks and CLI |
| `WHOAMI_MODELS_PATH` | another model list than `curation/models.json` (the models the curator UI drafts with) |
| `WHOAMI_CONTACT` | a contact added to the user agent (Wikipedia asks automated clients for one) |
| `WHOAMI_LLM_BASE_URL`, `WHOAMI_LLM_MODEL` | the command line's model endpoint; Ollama at `http://127.0.0.1:11434/v1` by default (native `/api/chat`), local Ollama endpoints only; the curator UI uses `curation/models.json` |
| `WHOAMI_LLM_FIRST_TOKEN_TIMEOUT`, `WHOAMI_LLM_TIMEOUT` | seconds for a call's first output (default 1800) and between later output (default 300) |
| `WHOAMI_LLM_NUM_CTX` | Ollama's context window (default 16384) |
| `VITE_API_URL`, `VITE_DEFAULT_CATALOG` | frontend API base and default catalog |

## Known limits

Markers are autosomal only (the schema places chromosomes 1 to 22). All
providers are assumed to report the forward strand; the pages say so. The
model path needs a local Ollama endpoint; without one the template drafter
produces educational entries for traits the GWAS Catalog does not cover, and
the curator fills in the allele direction from the included papers.
