import { useEffect, useRef, useState } from 'react';

import {
  adoptRunDraft,
  fetchCuratorRuns,
  fetchRunDraft,
  redraftRun,
} from '../../services/curatorApi';
import type {
  EntrySection,
  ModelInfo,
  RunSummary,
  TraitEntry,
} from '../../types/api';
import Button from '../Button';
import { firstUsableModel } from '../../utils/models';
import ModelSelect from './ModelSelect';

type Props = {
  traitId: string;
  models: ModelInfo[];
  // A redraft adds a run; "Use this draft" replaces the trait's draft file.
  onRedrafted: () => void;
  onAdopted: () => void;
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

// One run's draft as plain text, so two runs can be read side by side.
function DraftColumn({ run, entry }: { run: RunSummary; entry: TraitEntry }) {
  const outcomes =
    'outcomes' in entry.interpretation
      ? Object.entries(entry.interpretation.outcomes)
      : [];

  return (
    <div className="ui-panel-subtle min-w-0">
      <p className="ui-eyebrow">{run.model ?? 'template'}</p>
      <p className="ui-detail-note">
        {run.sections} sections · {run.seconds.toFixed(0)} s
        {metricsLine(run) ? ` · ${metricsLine(run)}` : ''}
      </p>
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

function RunsPanel({ traitId, models, onRedrafted, onAdopted }: Props) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [attempt, setAttempt] = useState(0);
  const [chosenModel, setChosenModel] = useState<string | null>(null);
  const modelId = chosenModel ?? firstUsableModel(models) ?? '';
  const [compared, setCompared] = useState<string[]>([]);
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
          setMessage(error instanceof Error ? error.message : String(error));
        }
      });
    return () => controller.abort();
  }, [traitId, attempt]);

  // A ticked run's draft is fetched the first time it is ticked.
  function toggleCompare(runId: string) {
    if (!requested.current.has(runId)) {
      requested.current.add(runId);
      fetchRunDraft(runId)
        .then((entry) => setDrafts((known) => ({ ...known, [runId]: entry })))
        .catch((error: unknown) => {
          requested.current.delete(runId); // ticking it again retries
          setMessage(error instanceof Error ? error.message : String(error));
        });
    }
    setCompared((ticked) =>
      ticked.includes(runId)
        ? ticked.filter((id) => id !== runId)
        : [...ticked, runId].slice(-2),
    );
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
      setAttempt((count) => count + 1);
      done();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy('');
    }
  }

  function redraft(run: RunSummary) {
    void act(
      `redraft ${run.run_id}`,
      async () => {
        const result = await redraftRun(run.run_id, { model_id: modelId });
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
      onRedrafted,
    );
  }

  function adopt(run: RunSummary) {
    const replace = window.confirm(
      `Replace drafts/${traitId}.json with the draft of run ${run.run_id}? ` +
        'Edits saved to that file are lost.',
    );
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

  const comparedRuns = compared
    .map((runId) => runs.find((run) => run.run_id === runId))
    .filter((run): run is RunSummary => Boolean(run));

  return (
    <section className="ui-panel">
      <p className="ui-eyebrow">runs</p>
      <h3 className="ui-section-title">Drafts of this trait by model</h3>
      <p className="ui-item-body">
        A redraft reads the saved research of its run, so models are compared on
        the same input: for the fairest comparison, redraft one run with each
        model and compare those redrafts. A redraft never replaces the
        trait&apos;s draft: &quot;Use this draft&quot; does. Tick two runs to
        read them side by side.
      </p>

      <div className="mt-md max-w-xl">
        <ModelSelect
          models={models}
          value={modelId}
          onChange={setChosenModel}
          disabled={Boolean(busy)}
          allowTemplate={false}
        />
      </div>

      {busy.startsWith('redraft') ? (
        <p className="ui-panel-accent mt-sm text-sm" role="status">
          Drafting with the chosen model; this can take several minutes.
        </p>
      ) : null}
      {message ? (
        <p className="ui-detail-note mt-sm" role="status">
          {message}
        </p>
      ) : null}

      <ul className="mt-md grid gap-2xs">
        {runs.map((run) => (
          <li
            key={run.run_id}
            className="ui-panel-subtle flex flex-wrap items-center gap-sm"
          >
            <label className="flex items-center gap-2xs text-sm text-content-muted">
              <input
                type="checkbox"
                className="accent-brand"
                checked={compared.includes(run.run_id)}
                onChange={() => toggleCompare(run.run_id)}
                disabled={!run.has_draft}
              />
              Compare
            </label>
            <span className="min-w-0 flex-1 text-sm text-content">
              {run.run_id} · {run.model ?? run.drafter ?? 'no draft'} ·{' '}
              {run.seconds.toFixed(0)} s · {run.sections} sections ·{' '}
              {run.template_slots} template
              {run.error ? ` · ${run.error}` : ''}
              {run.drafting
                ? ' · still running (reload the page to update)'
                : ''}
              {run.finished === false && !run.drafting
                ? ' · not finished and not drafting in this app: stopped, or ' +
                  'drafting from the command line (Redraft resumes a stopped run)'
                : ''}
            </span>
            <Button
              variant="secondary"
              // A stopped run has its research saved, so it can be resumed;
              // one still drafting is not drafted a second time meanwhile.
              disabled={
                Boolean(busy) ||
                !modelId ||
                Boolean(run.drafting) ||
                (!run.has_draft && run.finished !== false)
              }
              onClick={() => redraft(run)}
            >
              Redraft
            </Button>
            <Button
              variant="secondary"
              disabled={Boolean(busy) || !run.has_draft}
              onClick={() => adopt(run)}
            >
              Use this draft
            </Button>
          </li>
        ))}
        {runs.length === 0 ? (
          <li className="ui-detail-note">No saved runs for this trait.</li>
        ) : null}
      </ul>

      {comparedRuns.length > 0 ? (
        <div className="mt-lg grid grid-cols-1 gap-md md:grid-cols-2">
          {comparedRuns.map((run) =>
            drafts[run.run_id] ? (
              <DraftColumn
                key={run.run_id}
                run={run}
                entry={drafts[run.run_id]}
              />
            ) : (
              <p key={run.run_id} className="ui-detail-note">
                Loading {run.run_id}...
              </p>
            ),
          )}
        </div>
      ) : null}
    </section>
  );
}

export default RunsPanel;
