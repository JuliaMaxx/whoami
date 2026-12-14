import { useEffect, useId, useRef, useState } from 'react';

import { useActiveRuns } from '../../context/ActiveRunsContext';
import { useConfirm } from '../../context/ConfirmContext';
import {
  adoptRunDraft,
  deleteRun,
  fetchCuratorRuns,
  fetchRun,
  fetchRunDraft,
  redraftRun,
  runCuratorResearch,
} from '../../services/curatorApi';
import type {
  EntrySection,
  ModelInfo,
  RunRecord,
  RunStatus,
  RunSummary,
  Seed,
  StepRecord,
  TraitEntry,
} from '../../types/api';
import {
  TEMPLATE_ONLY,
  firstUsableModel,
  modelLabel,
} from '../../utils/models';
import {
  countOf,
  duration,
  groupWarnings,
  localModelBusy,
  plainDate,
  stepLabel,
} from '../../utils/runs';
import Button from '../Button';
import Checkbox from '../Checkbox';
import ModelSelect from './ModelSelect';
import RunSeed from './RunSeed';

type Props = {
  traitId: string;
  // provenance.run_id of the trait's current draft file (drafts folder), or null
  inUseRunId: string | null;
  // The run the trait's approved catalog entry was drafted by, or null.
  approvedRunId: string | null;
  // Whether drafts/<trait>.json exists ("Use this draft" replaces it).
  hasDraftFile: boolean;
  // The trait's seed now (the Seed tab): each run's seed is compared to it.
  currentSeed: Seed | null;
  // Makes a run's seed the trait's seed.
  onUseSeed: (seed: Seed) => Promise<unknown>;
  models: ModelInfo[];
  // a run/redraft finished or "Use this draft" happened: lists and the open entry reload
  onChanged: () => void;
  onAdopted: () => void;
};

// The backend's default number of sources to fetch per search.
const SOURCE_LIMIT = 20;
const POLL_MS = 5000;

const statusBadges: Record<RunStatus, { label: string; className: string }> = {
  running: {
    label: 'running',
    className: 'border-brand-line bg-brand-soft text-content-accent',
  },
  ok: { label: 'ok', className: 'ui-badge-success' },
  warnings: { label: 'warnings', className: 'ui-badge-warning' },
  failed: { label: 'failed', className: 'ui-badge-danger' },
  cancelled: {
    label: 'cancelled',
    className: 'border-border bg-surface-overlay text-content-faint',
  },
};

const stepTones: Record<StepRecord['status'], string> = {
  ok: 'ui-badge-success',
  failed: 'ui-badge-danger',
  skipped: 'border-border bg-surface-overlay text-content-faint',
};

function sectionsOf(entry: TraitEntry): [string, EntrySection[]][] {
  const { layers } = entry.texts;
  return [
    ['Simple', layers.simple],
    ['Genetic', layers.genetic],
    ['Technical', layers.technical],
    ['Practical takeaway', entry.texts.practical_takeaway],
    ['Research spotlight', entry.texts.research_spotlight],
  ];
}

// The measures worth reading next to a draft, from the run's metrics.
const SHOWN_METRICS: [string, string][] = [
  ['words_sections', 'words'],
  ['flesch_reading_ease', 'Flesch reading ease'],
  ['fk_grade', 'school grade'],
  ['everyday_per_100', 'everyday words per 100'],
  ['jargon_per_100', 'jargon per 100'],
  ['copied_share', 'copied from sources'],
  ['tokens_per_second', 'tokens/s'],
];

function metricsLine(run: RunSummary) {
  const metrics = run.metrics ?? {};
  return SHOWN_METRICS.filter(([name]) => name in metrics)
    .map(([name, label]) => `${label} ${metrics[name]}`)
    .join(' · ');
}

function errorText(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}

// One run's draft as plain text, so two runs can be read side by side: the
// run's facts as badges on top, then its seed and its text.
function DraftColumn({
  run,
  entry,
  modelName,
  approved,
  inUse,
  current,
  against,
}: {
  run: RunSummary;
  entry: TraitEntry;
  modelName: string | null;
  approved: boolean;
  inUse: boolean;
  current: Seed | null;
  // The other compared run's seed: the rows that differ are marked.
  against: Seed | null;
}) {
  const outcomes =
    'outcomes' in entry.interpretation
      ? Object.entries(entry.interpretation.outcomes)
      : [];
  const badge = statusBadges[run.status ?? 'ok'];

  return (
    <div className="ui-panel-subtle min-w-0 md:ui-scroll-area md:max-h-[36rem]">
      <div className="flex flex-wrap items-center gap-2xs">
        <span className="ui-badge">
          {modelName ?? run.model ?? 'template text'}
        </span>
        <span className={`ui-result-badge ${badge.className}`}>
          {badge.label}
        </span>
        {approved ? (
          <span className="ui-result-badge ui-badge-success">Approved</span>
        ) : null}
        {inUse ? (
          <span className="ui-result-badge ui-badge-success">In use</span>
        ) : null}
      </div>
      <div className="mt-2xs flex flex-wrap gap-2xs">
        <span className="ui-pill text-xs">{plainDate(run.started_at)}</span>
        <span className="ui-pill text-xs">{duration(run.seconds)}</span>
        <span className="ui-pill text-xs">
          {countOf(run.sections, 'section')}
        </span>
      </div>
      {metricsLine(run) ? (
        <p className="ui-detail-note mt-2xs wrap-anywhere">
          {metricsLine(run)}
        </p>
      ) : null}
      {run.seed ? (
        <RunSeed
          seed={run.seed}
          limit={run.limit}
          current={current}
          against={against}
          defaultOpen
        />
      ) : null}
      <p className="ui-item-body mt-sm">{entry.texts.description}</p>
      {outcomes.map(([key, outcome]) => (
        <p key={key} className="ui-detail-note mt-2xs">
          {outcome.label}: {outcome.headline}
        </p>
      ))}
      {sectionsOf(entry).map(([layer, sections]) => (
        <div key={layer} className="mt-md">
          <p className="ui-eyebrow">{layer}</p>
          {sections.map((section, index) => (
            <div key={`${layer}-${index}`} className="mt-xs">
              <p className="text-sm font-semibold text-content">
                {section.title}
              </p>
              <p className="text-sm leading-regular text-content-subtle">
                {section.body}
              </p>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

// A long list: its own scroll on a desktop; on a phone the card folds.
const LIST = 'mt-2xs grid gap-4xs md:ui-scroll-area md:max-h-60';

// What a run did: its steps, its checks and its warnings, grouped.
function RecordView({ record }: { record: RunRecord }) {
  const steps = record.steps ?? [];
  const checks = record.checks ?? [];
  const groups = groupWarnings(record.warnings ?? []);
  const notes: [string, string[]][] = [
    ['notes about the evidence', groups.evidence],
    ['notes about the drafting', groups.drafting],
  ];

  return (
    <div className="mt-sm grid gap-sm">
      {record.error ? (
        <p className="ui-panel-error" role="alert">
          {record.error}
        </p>
      ) : null}
      {steps.length > 0 ? (
        <div>
          <p className="ui-eyebrow">steps</p>
          <ul className={LIST}>
            {steps.map((step, index) => (
              <li
                key={`${index}-${step.name}`}
                className="flex flex-wrap items-center gap-2xs text-sm text-content-subtle"
              >
                <span className={`ui-result-badge ${stepTones[step.status]}`}>
                  {step.status}
                </span>
                <span className="wrap-anywhere">
                  {stepLabel(step.name)} · {duration(step.seconds)}
                </span>
                {step.detail ? (
                  <span className="ui-detail-note basis-full wrap-anywhere">
                    {step.detail}
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="ui-detail-note">No step has finished yet.</p>
      )}

      {checks.length > 0 ? (
        <div>
          <p className="ui-eyebrow">checks · {checks.length}</p>
          <ul className={LIST}>
            {checks.map((check, index) => (
              <li
                key={`${index}-${check.name}`}
                className="text-xs leading-regular text-content-subtle wrap-anywhere"
              >
                <span
                  className={
                    check.level === 'error'
                      ? 'text-danger-content-soft'
                      : 'text-warning-content'
                  }
                >
                  {check.level}
                </span>
                : {check.message}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {groups.network.length > 0 ? (
        <details className="ui-fold rounded-sm border border-border p-sm">
          <summary className="text-sm text-warning-content">
            {groups.network.length} request
            {groups.network.length === 1 ? '' : 's'} failed
            {groups.urls.length > 0
              ? ` (${groups.urls.length} address${groups.urls.length === 1 ? '' : 'es'})`
              : ''}
          </summary>
          <ul className={LIST}>
            {groups.network.map((warning, index) => (
              <li
                key={`${index}-${warning}`}
                className="text-xs leading-regular text-content-subtle wrap-anywhere"
              >
                {warning}
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      {notes.map(([title, items]) =>
        items.length > 0 ? (
          <div key={title}>
            <p className="ui-eyebrow">
              {title} · {items.length}
            </p>
            <ul className={LIST}>
              {items.map((warning, index) => (
                <li
                  key={`${index}-${warning}`}
                  className="text-xs leading-regular text-content-subtle wrap-anywhere"
                >
                  {warning}
                </li>
              ))}
            </ul>
          </div>
        ) : null,
      )}
    </div>
  );
}

type CardProps = {
  run: RunSummary;
  // The model's name as the model list gives it ("Qwen 2.5 7B"), or null.
  modelName: string | null;
  inUse: boolean;
  approved: boolean;
  compared: boolean;
  // Unfolded: its steps, checks and notes show.
  open: boolean;
  onToggle: () => void;
  busy: boolean;
  // Why Redraft cannot start now, or ''.
  redraftBlocked: string;
  onRedraft: () => void;
  onAdopt: () => void;
  onCompare: () => void;
  onDelete: () => void;
  currentSeed: Seed | null;
  onUseSeed: () => void;
};

// One saved run, folded to a line; unfolded it reads its record (again every
// 5 s while the run is still going).
function RunCard({
  run,
  modelName,
  inUse,
  approved,
  compared,
  open,
  onToggle,
  busy,
  redraftBlocked,
  onRedraft,
  onAdopt,
  onCompare,
  onDelete,
  currentSeed,
  onUseSeed,
}: CardProps) {
  const bodyId = useId();
  const { runs, cancel } = useActiveRuns();
  const active = runs.find((item) => item.run_id === run.run_id);
  const running = run.status === 'running' || Boolean(active);
  const [record, setRecord] = useState<RunRecord | null>(null);
  const [problem, setProblem] = useState('');
  // Every run has notes; the yellow badge is kept for runs whose checks
  // report something.
  const checked = (run.check_errors ?? 0) + (run.check_warnings ?? 0) > 0;
  const badge =
    statusBadges[
      running
        ? 'running'
        : run.status === 'warnings' && !checked
          ? 'ok'
          : run.status
    ];
  // A redraft reads the run's saved research: it needs every search made.
  // A run cancelled or failed during the searches has none.
  const canRedraft = run.researched;

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const controller = new AbortController();
    let timer: number | undefined;
    const load = () => {
      fetchRun(run.run_id, controller.signal)
        .then((data) => {
          setRecord(data);
          setProblem('');
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            setProblem(errorText(error));
          }
        });
      if (running) {
        timer = window.setTimeout(load, POLL_MS);
      }
    };
    load();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [open, running, run.run_id]);

  const facts = [
    duration(run.seconds),
    countOf(run.sections, 'section'),
    // Only a model's draft can fall back to template text.
    run.drafter === 'llm' ? countOf(run.template_slots, 'template slot') : '',
    countOf(run.warning_count ?? 0, 'note'),
    `checks: ${countOf(run.check_errors ?? 0, 'error')}, ${countOf(run.check_warnings ?? 0, 'warning')}`,
  ].filter(Boolean);
  const drafter =
    modelName ?? (run.drafter === 'template' ? 'template text' : '');
  // Why a button is off, shown as its tooltip.
  const busyReason = running
    ? 'the run is still going'
    : busy
      ? 'wait for the action in progress'
      : '';
  const adoptBlocked =
    busyReason ||
    (!run.has_draft
      ? 'this run wrote no draft'
      : inUse
        ? "this run's draft is the trait's draft already"
        : '');
  const redraftReason =
    busyReason ||
    (!canRedraft ? 'the searches of this run did not finish' : '') ||
    redraftBlocked;
  // What is off for this run itself, in words: a phone shows no tooltip.
  // (Why nothing can start right now is said once, above the list.)
  const offNotes = running
    ? []
    : [
        canRedraft
          ? ''
          : 'Redraft is off: the searches of this run did not finish; use Run again.',
        run.has_draft ? '' : 'Use this draft is off: this run wrote no draft.',
      ].filter(Boolean);

  return (
    <li className="ui-panel-subtle min-w-0">
      <div className="flex flex-wrap items-start gap-sm">
        <button
          type="button"
          className="flex min-w-0 flex-1 basis-full items-start gap-2xs text-left sm:basis-0"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={onToggle}
        >
          <span
            aria-hidden="true"
            className={`ui-transition mt-4xs text-content-faint ${open ? 'rotate-90' : ''}`}
          >
            ▸
          </span>
          <span className="min-w-0">
            <span className="flex flex-wrap items-center gap-2xs">
              <span className="text-sm font-semibold text-content">
                {plainDate(run.started_at)}
              </span>
              {drafter ? (
                <span className="text-sm text-content-muted wrap-anywhere">
                  {drafter}
                </span>
              ) : null}
              <span className={`ui-result-badge ${badge.className}`}>
                {badge.label}
              </span>
              {approved ? (
                <span className="ui-result-badge ui-badge-success">
                  Approved
                </span>
              ) : null}
              {inUse ? (
                <span className="ui-result-badge ui-badge-success">In use</span>
              ) : null}
            </span>
            <span className="ui-detail-note block wrap-anywhere">
              {facts.join(' · ')}
              {run.finished === false && !running
                ? ' · stopped before it finished: Redraft resumes it'
                : ''}
            </span>
            <span className="ui-detail-note block wrap-anywhere">
              run {run.run_id}
            </span>
          </span>
        </button>

        <div className="flex flex-wrap items-center gap-2xs">
          {running ? (
            active?.cancelling ? (
              <span className="ui-detail-note" role="status">
                Stopping…
              </span>
            ) : (
              <Button
                variant="secondary"
                onClick={() =>
                  void cancel(run.run_id).catch((error: unknown) =>
                    setProblem(errorText(error)),
                  )
                }
              >
                Cancel
              </Button>
            )
          ) : null}
          <Button
            variant="secondary"
            disabled={Boolean(redraftReason)}
            title={redraftReason || undefined}
            onClick={onRedraft}
          >
            Redraft
          </Button>
          <Button
            variant="secondary"
            disabled={Boolean(adoptBlocked)}
            title={adoptBlocked || undefined}
            onClick={onAdopt}
          >
            Use this draft
          </Button>
          {/* Two drafts side by side need a wide screen. */}
          <span className="hidden lg:inline-flex">
            <Checkbox
              checked={compared}
              onChange={onCompare}
              disabled={!run.has_draft}
              label="Compare"
              ariaLabel={`Compare run ${run.run_id}`}
              tooltip="Show this run's draft next to another one."
            />
          </span>
          {!running ? (
            <Button
              variant="danger"
              disabled={busy || approved}
              title={
                approved
                  ? 'This run drafted the approved entry; it stays as its record'
                  : busy
                    ? 'wait for the action in progress'
                    : 'Delete this run for good'
              }
              onClick={onDelete}
            >
              Delete
            </Button>
          ) : null}
        </div>
      </div>

      {run.seed ? (
        <RunSeed
          seed={run.seed}
          limit={run.limit}
          current={currentSeed}
          onUse={onUseSeed}
          busy={busy || running}
        />
      ) : !running ? (
        <p className="ui-detail-note mt-sm">
          This run kept no copy of its seed (it is older than the seed record).
        </p>
      ) : null}

      {offNotes.length > 0 ? (
        <p className="ui-detail-note mt-2xs wrap-anywhere">
          {offNotes.join(' ')}
        </p>
      ) : null}
      {problem ? (
        <p className="ui-detail-note mt-sm wrap-anywhere" role="status">
          {problem}
        </p>
      ) : null}

      <div id={bodyId} hidden={!open}>
        {open && record ? <RecordView record={record} /> : null}
        {open && !record && !problem ? (
          <p className="ui-detail-note mt-sm" role="status">
            Loading the run record…
          </p>
        ) : null}
      </div>
    </li>
  );
}

function RunsPanel({
  traitId,
  inUseRunId,
  approvedRunId,
  hasDraftFile,
  currentSeed,
  onUseSeed,
  models,
  onChanged,
  onAdopted,
}: Props) {
  const ask = useConfirm();
  const { runs: activeRuns, endedCount, refresh } = useActiveRuns();
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [attempt, setAttempt] = useState(0);
  // null until the curator picks one: then the default model is shown.
  const [chosenModel, setChosenModel] = useState<string | null>(null);
  const modelId = chosenModel ?? firstUsableModel(models) ?? TEMPLATE_ONLY;
  const [compared, setCompared] = useState<string[]>([]);
  // The unfolded run cards; a run started here unfolds when it ends.
  const [openRuns, setOpenRuns] = useState<string[]>([]);
  const [drafts, setDrafts] = useState<Record<string, TraitEntry>>({});
  const [busy, setBusy] = useState('');
  const [message, setMessage] = useState('');
  const requested = useRef(new Set<string>()); // drafts asked for once

  useEffect(() => {
    const controller = new AbortController();
    fetchCuratorRuns(traitId, controller.signal)
      .then(setRuns)
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setMessage(errorText(error));
        }
      });
    return () => controller.abort();
  }, [traitId, attempt, endedCount]);

  const chosen = models.find((model) => model.id === modelId);
  const isLocal = chosen?.provider === 'ollama';
  const localBusy = isLocal ? localModelBusy(activeRuns, models) : '';
  const runBlocked = localBusy;
  const redraftBlocked =
    modelId === TEMPLATE_ONLY
      ? 'choose a model to redraft: a redraft always uses one'
      : localBusy;

  // A ticked run's draft is fetched the first time it is ticked.
  function toggleCompare(runId: string) {
    if (!requested.current.has(runId)) {
      requested.current.add(runId);
      fetchRunDraft(runId)
        .then((entry) => setDrafts((known) => ({ ...known, [runId]: entry })))
        .catch((error: unknown) => {
          requested.current.delete(runId); // ticking it again retries
          setMessage(errorText(error));
        });
    }
    setCompared((ticked) =>
      ticked.includes(runId)
        ? ticked.filter((id) => id !== runId)
        : [...ticked, runId].slice(-2),
    );
  }

  function showRun(runId: string) {
    setOpenRuns((open) => (open.includes(runId) ? open : [...open, runId]));
  }

  async function act(
    label: string,
    work: () => Promise<string>,
    done: () => void,
  ) {
    setBusy(label);
    setMessage('');
    try {
      setMessage(await work());
      done();
    } catch (error) {
      setMessage(errorText(error));
    } finally {
      setBusy('');
      setAttempt((count) => count + 1);
    }
  }

  function runAgain() {
    void act(
      'run',
      async () => {
        const started = runCuratorResearch({
          trait: traitId,
          use_llm: modelId !== TEMPLATE_ONLY,
          model_id: modelId || null,
          // The new draft stays in its run: "Use this draft" adopts it.
          overwrite: false,
          limit: SOURCE_LIMIT,
        });
        refresh(); // the header pill shows the run while it goes
        setAttempt((count) => count + 1);
        const result = await started;
        showRun(result.run.run_id);
        if (result.run.cancelled) {
          return `Run ${result.run.run_id} was cancelled; no draft was written.`;
        }
        if (result.run.error) {
          return `Run ${result.run.run_id} failed: ${result.run.error}`;
        }
        if (result.draft) {
          return `Run ${result.run.run_id} wrote the trait's draft.`;
        }
        return result.message ?? `Run ${result.run.run_id} is done.`;
      },
      onChanged,
    );
  }

  function redraft(run: RunSummary) {
    void act(
      `redraft ${run.run_id}`,
      async () => {
        const started = redraftRun(run.run_id, { model_id: modelId });
        refresh();
        setAttempt((count) => count + 1);
        const result = await started;
        showRun(result.run.run_id);
        if (result.run.cancelled) {
          return `Redraft ${result.run.run_id} was cancelled.`;
        }
        if (result.run.error) {
          return `The redraft failed: ${result.run.error}`;
        }
        if (result.run.drafter !== 'llm') {
          const warnings = result.run.warnings ?? [];
          const why =
            warnings[warnings.length - 1] ?? 'the model did not answer';
          return `Run ${result.run.run_id} fell back to the template text: ${why}`;
        }
        return `Redrafted as run ${result.run.run_id}. Tick it to compare it.`;
      },
      onChanged,
    );
  }

  async function adopt(run: RunSummary) {
    const replace =
      !hasDraftFile ||
      (await ask({
        title: 'Use the draft of this run?',
        message: `It replaces the pipeline draft of this trait; edits saved to that draft are lost.`,
        confirmLabel: 'Use this draft',
        danger: true,
      }));
    if (!replace) {
      return;
    }
    void act(
      `use ${run.run_id}`,
      async () => {
        await adoptRunDraft(run.run_id);
        return `The draft of run ${run.run_id} is now the trait's draft.`;
      },
      onAdopted,
    );
  }

  async function remove(run: RunSummary) {
    const yes = await ask({
      title: 'Delete this run for good?',
      message: `Run ${run.run_id}: its research and its draft go with it.`,
      confirmLabel: 'Delete run',
      danger: true,
    });
    if (!yes) {
      return;
    }
    void act(
      `delete ${run.run_id}`,
      async () => {
        await deleteRun(run.run_id);
        setCompared((ticked) => ticked.filter((id) => id !== run.run_id));
        return `Run ${run.run_id} was deleted.`;
      },
      () => undefined,
    );
  }

  async function takeSeed(run: RunSummary) {
    if (!run.seed) {
      return;
    }
    const seed = run.seed;
    const yes = await ask({
      title: 'Use the seed of this run?',
      message:
        'It replaces the trait’s seed (the Seed tab); the next run starts from it.',
      confirmLabel: 'Use this seed',
    });
    if (!yes) {
      return;
    }
    void act(
      `seed ${run.run_id}`,
      async () => {
        await onUseSeed(seed);
        return `The seed of run ${run.run_id} is now the trait's seed.`;
      },
      () => undefined,
    );
  }

  const comparedRuns = compared
    .map((runId) => runs.find((run) => run.run_id === runId))
    .filter((run): run is RunSummary => Boolean(run));

  return (
    <section className="ui-panel min-w-0" data-tooltip-boundary>
      <p className="ui-eyebrow">runs</p>
      <h3 className="ui-section-title">Runs of this trait</h3>
      <p className="ui-item-body">
        Run again searches the sources afresh with the trait&apos;s seed (the
        Seed tab); each run below shows the seed it started from. A redraft
        reads the saved research of its run, so models are compared on the same
        input. Neither replaces the trait&apos;s draft: &quot;Use this
        draft&quot; does, for any run. Only finished runs are kept.
      </p>

      <div className="mt-md grid gap-sm">
        <div className="flex flex-wrap items-start gap-sm">
          <div className="w-full sm:w-auto sm:min-w-[16rem]">
            <ModelSelect
              models={models}
              value={modelId}
              onChange={setChosenModel}
              disabled={Boolean(busy)}
            />
          </div>
          <Button
            disabled={Boolean(busy) || Boolean(runBlocked)}
            title={
              runBlocked ||
              (busy ? 'wait for the action in progress' : undefined)
            }
            onClick={runAgain}
          >
            {busy === 'run' ? 'Running…' : 'Run again'}
          </Button>
          {runBlocked ? (
            <span className="ui-detail-note wrap-anywhere">
              Not now: {runBlocked}.
            </span>
          ) : null}
        </div>
        {redraftBlocked && !runBlocked && modelId === TEMPLATE_ONLY ? (
          <p className="ui-detail-note">Redraft: {redraftBlocked}.</p>
        ) : null}
      </div>

      {busy === 'run' || busy.startsWith('redraft') ? (
        <p className="ui-panel-accent mt-sm text-sm" role="status">
          {busy === 'run'
            ? 'Running: searches, then the draft; this can take several minutes. You may leave the page: the run goes on and the indicator at the bottom of the screen follows it.'
            : 'Drafting with the chosen model; this can take several minutes.'}
        </p>
      ) : null}
      {message ? (
        <p className="ui-detail-note mt-sm wrap-anywhere" role="status">
          {message}
        </p>
      ) : null}

      {comparedRuns.length > 0 ? (
        <div className="mt-md hidden lg:block">
          <p className="ui-detail-note">
            Two runs at a time: ticking a third replaces the older one.
          </p>
          <div className="mt-2xs grid grid-cols-1 gap-md md:grid-cols-2">
            {comparedRuns.map((run) =>
              drafts[run.run_id] ? (
                <DraftColumn
                  key={run.run_id}
                  run={run}
                  entry={drafts[run.run_id]}
                  modelName={modelLabel(models, run.model)}
                  approved={run.run_id === approvedRunId}
                  inUse={run.run_id === inUseRunId}
                  current={currentSeed}
                  against={
                    comparedRuns.find((other) => other.run_id !== run.run_id)
                      ?.seed ?? null
                  }
                />
              ) : (
                <p key={run.run_id} className="ui-detail-note">
                  Loading the draft…
                </p>
              ),
            )}
          </div>
        </div>
      ) : null}

      <ul className="mt-md grid gap-2xs">
        {runs.map((run) => (
          <RunCard
            key={run.run_id}
            run={run}
            modelName={modelLabel(models, run.model)}
            inUse={run.run_id === inUseRunId}
            approved={run.run_id === approvedRunId}
            compared={compared.includes(run.run_id)}
            open={openRuns.includes(run.run_id)}
            onToggle={() =>
              setOpenRuns((open) =>
                open.includes(run.run_id)
                  ? open.filter((id) => id !== run.run_id)
                  : [...open, run.run_id],
              )
            }
            busy={Boolean(busy)}
            redraftBlocked={redraftBlocked}
            onRedraft={() => redraft(run)}
            onAdopt={() => void adopt(run)}
            onCompare={() => toggleCompare(run.run_id)}
            onDelete={() => void remove(run)}
            currentSeed={currentSeed}
            onUseSeed={() => void takeSeed(run)}
          />
        ))}
        {runs.length === 0 ? (
          <li className="ui-detail-note">No saved runs for this trait.</li>
        ) : null}
      </ul>
    </section>
  );
}

export default RunsPanel;
