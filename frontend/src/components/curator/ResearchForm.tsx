import { type FormEvent, useId, useState } from 'react';

import type {
  CuratorStatus,
  ModelInfo,
  ResearchRequest,
  ResearchResponse,
  RunRecord,
  StepRecord,
} from '../../types/api';
import Button from '../Button';
import { TEMPLATE_ONLY, firstUsableModel } from '../../utils/models';
import ModelSelect from './ModelSelect';

type Props = {
  status: CuratorStatus;
  models: ModelInfo[];
  isRunning: boolean;
  result: ResearchResponse | null;
  errorMessage: string;
  onRun: (request: ResearchRequest) => void;
};

// The backend's default number of sources to fetch per search.
const SOURCE_LIMIT = 20;

const stepTones: Record<StepRecord['status'], string> = {
  ok: 'ui-badge-success',
  failed: 'ui-badge-danger',
  skipped: 'border-border bg-surface-overlay text-content-faint',
};

function RunRecordView({
  run,
  draft,
  message,
}: {
  run: RunRecord;
  draft: ResearchResponse['draft'];
  message: ResearchResponse['message'];
}) {
  const steps = run.steps ?? [];
  const checks = run.checks ?? [];
  const warnings = run.warnings ?? [];

  return (
    <div className="ui-panel-subtle mt-md">
      <p className="ui-eyebrow">run {run.run_id}</p>
      <p className="ui-item-body">
        {run.trait_name} · drafter: {run.drafter ?? 'none'} ·{' '}
        {run.seconds.toFixed(1)} s
        {run.llm ? ` · ${run.llm.model} (${run.llm.calls} calls)` : ''}
      </p>

      {run.error ? (
        <p className="ui-panel-error mt-sm" role="alert">
          {run.error}
        </p>
      ) : null}

      <p className="ui-item-body" role="status">
        {draft
          ? `Draft written: ${draft.name} (${draft.trait_id}) in the drafts folder.`
          : (message ?? 'No draft was written.')}
      </p>

      {steps.length > 0 ? (
        <ul className="mt-sm grid gap-2xs">
          {steps.map((step, index) => (
            <li
              key={`${index}-${step.name}`}
              className="flex flex-wrap items-center gap-2xs text-sm text-content-subtle"
            >
              <span className={`ui-result-badge ${stepTones[step.status]}`}>
                {step.status}
              </span>
              <span>
                {step.name} · {step.seconds.toFixed(1)} s
              </span>
              {step.detail ? (
                <span className="ui-detail-note basis-full">{step.detail}</span>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}

      {checks.length > 0 ? (
        <div className="mt-sm">
          <p className="ui-eyebrow">checks</p>
          <ul className="mt-2xs grid gap-4xs">
            {checks.map((check, index) => (
              <li
                key={`${index}-${check.name}`}
                className="text-xs leading-regular text-content-subtle"
              >
                {check.level}: {check.message}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {warnings.length > 0 ? (
        <div className="mt-sm">
          <p className="ui-eyebrow">warnings</p>
          <ul className="mt-2xs grid gap-4xs">
            {warnings.map((warning, index) => (
              <li
                key={`${index}-${warning}`}
                className="text-xs leading-regular text-warning-content"
              >
                {warning}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {run.draft_path ? (
        <p className="ui-detail-note mt-sm break-all">{run.draft_path}</p>
      ) : null}
    </div>
  );
}

function ResearchForm({
  status,
  models,
  isRunning,
  result,
  errorMessage,
  onRun,
}: Props) {
  const traitInputId = useId();
  const modelInputId = useId();
  const [trait, setTrait] = useState('');
  // null until the curator picks one: then the default model is shown.
  const [chosenModel, setChosenModel] = useState<string | null>(null);
  const modelId = chosenModel ?? firstUsableModel(models);
  const [overwrite, setOverwrite] = useState(false);
  const canRun = trait.trim().length > 0 && !isRunning;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canRun) {
      return;
    }

    onRun({
      trait: trait.trim(),
      // modelId is null while the model list loads: the backend default.
      use_llm: modelId !== TEMPLATE_ONLY,
      model_id: modelId || null,
      overwrite,
      limit: SOURCE_LIMIT,
    });
  }

  return (
    <form className="ui-panel" onSubmit={handleSubmit}>
      <p className="ui-eyebrow">research</p>
      <h2 className="ui-section-title">Research a trait</h2>
      <p className="ui-item-body">
        Runs the pipeline for one trait and writes a draft. The run answers only
        when it is done, which can take a few minutes with the model on. You may
        close the page: the run finishes on the server, and after a reload its
        draft is in the list (unless the trait already had a draft and Overwrite
        was off: then the new draft stays in its run folder).
      </p>

      <div className="mt-lg grid gap-sm">
        <label htmlFor={traitInputId} className="ui-filter-label">
          <span>Trait name</span>
          <input
            id={traitInputId}
            className="ui-search-input font-normal"
            value={trait}
            onChange={(event) => setTrait(event.target.value)}
            placeholder="e.g. lactose intolerance"
            disabled={isRunning}
          />
        </label>

        <label htmlFor={modelInputId} className="ui-filter-label">
          <span>Model that writes the text</span>
        </label>
        <ModelSelect
          id={modelInputId}
          models={models}
          value={modelId ?? ''}
          onChange={setChosenModel}
          disabled={isRunning}
        />
        <p className="ui-detail-note">
          The default is {status.llm_model}. Without a model the template
          drafter writes the text from the findings alone.
        </p>

        <label className="flex items-center gap-2xs text-sm text-content-muted">
          <input
            type="checkbox"
            className="accent-brand"
            checked={overwrite}
            onChange={(event) => setOverwrite(event.target.checked)}
            disabled={isRunning}
          />
          Overwrite an existing draft
        </label>

        <div>
          <Button type="submit" disabled={!canRun}>
            {isRunning ? 'Running...' : 'Run'}
          </Button>
        </div>
      </div>

      {isRunning ? (
        <p
          className="ui-panel-accent mt-md text-sm leading-regular text-content"
          role="status"
          aria-live="polite"
        >
          Researching &quot;{trait.trim()}&quot;. The pipeline fetches sources,
          resolves markers and drafts the entry before answering; keep this page
          open.
        </p>
      ) : null}

      {errorMessage ? (
        <p className="ui-panel-error mt-md" role="alert">
          {errorMessage}
        </p>
      ) : null}

      {result ? (
        <RunRecordView
          run={result.run}
          draft={result.draft}
          message={result.message}
        />
      ) : null}
    </form>
  );
}

export default ResearchForm;
