# Thesis evidence

This directory contains research material, separate from the application.
Bulky evidence directories (`experiments/`, `runs/`, `cache/`, `first-pass/`
and `blind/`), local archive inventories and generated reports are ignored by
Git. Preserve and distribute them separately when submitting the thesis;
a fresh Git checkout contains the protocols, notes, measurement CSVs and tooling.
The application catalogs remain in `../data/catalog/manual/` and
`../data/catalog/pipeline/`. Application seeds, model settings and prompts remain
in `../curation/`. Working runs and caches there are local, ignored artifacts.

- `EXPERIMENT.md`: original protocol and preregistration history.
- `effort.csv`, `readability.csv`, `model-ratings.csv`, `measurements.md`:
  measurement inputs and guidance.
- `first-pass/`: untouched manual and pipeline baselines.
- `runs/`, `cache/`: preserved source runs and source records referenced by the
  review notes, copied from local application history without changing it.
- `*_changes.md`, `manual_pipeline_draft_differences.md`: dated review notes.
  Statements about drafts and pending approval describe the review at that time;
  linked catalog entries represent the later approved versions.
- `experiments/model-comparison-20261123/`: original experiment and reviews.
- `experiments/model-comparison-20261207-controlled/`: controlled rerun,
  frozen inputs, raw exchanges, resource measurements and derived results.

The controlled rerun records 54 completed executions; its scientific review
status remains pending. Relocation does not change that status.

## Commands

Run these from the repository root with project dependencies installed:

```powershell
python -m backend.services.experiment report --out thesis/report.md
python -m backend.services.experiment blind alcohol_flush
python -m backend.services.experiment models --out thesis/model-comparison.md --csv thesis/model-comparison.csv
```

The report and comparison tooling stays in `backend/services/experiment` because
the curator also uses its shared diff functions. New ratings and blind sheets
use `thesis/`; older `curation/` layouts remain readable. First-pass capture now
defaults to `thesis/first-pass/`; `WHOAMI_FIRST_PASS_DIR` still overrides it.
Pipeline reports prefer the preserved pipeline first-pass snapshots before
falling back to local runs or working drafts.

## Historical paths and preservation

Experiment records, frozen source, manifests, scripts, logs and outputs were
moved without editing their bytes. Their recorded `curation/experiments/` paths
and machine-specific absolute paths are historical evidence. Do not rewrite
them or run old launchers directly in this relocated layout. To inspect or use
the historical tooling in its expected layout, export a separate working copy:

```powershell
python thesis/export_legacy_layout.py --destination ../thesis-legacy-workspace
```

The export recreates `curation/experiments/`, measurement files and first passes,
and copies the current project source/catalogs and available local source runs.
It does not reconstruct the historical machine, Python environment, Ollama models
or an old Git checkout. Use the frozen runtimes for historical model execution;
original preservation checks against changed project code may still report drift.
The export does not launch experiments or alter this repository.

`relocation-manifest.json` records original file hashes before relocation.
`archived-files.json` records the 32 files moved outside the repository to
`../genomic-trait-visualizer-archive-20261214/`: generated Python bytecode,
the launcher PID/STOP controls and an asparagus first pass with no counterpart
in the delivered catalogs or model comparison. No raw research exchanges,
measurement logs, failed attempts or frozen source were discarded.

Local `curation/runs/` remains available to the curator and is not included in
Git. Reporting merges local runs with the preserved `thesis/runs/` inputs,
preferring preserved copies of the same run. Experiment bundles also retain
their frozen research inputs. The caffeine first-pass snapshot differs from its
original run output in the trait name; both are preserved separately.
