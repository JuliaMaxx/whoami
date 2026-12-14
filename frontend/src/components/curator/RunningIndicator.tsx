import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { useActiveRuns } from '../../context/ActiveRunsContext';
import type { ActiveRunInfo } from '../../types/api';
import {
  elapsed,
  endedMessage,
  endedWithDraft,
  endedWithSavedRun,
  stepLabel,
} from '../../utils/runs';

function verb(run: ActiveRunInfo) {
  if (run.kind === 'discover') {
    return 'Discovering';
  }
  // A research run searches first and drafts last: "Running" covers both.
  return run.kind === 'redraft' ? 'Redrafting' : 'Running';
}

function RunRow({ run, now }: { run: ActiveRunInfo; now: number }) {
  const { cancel } = useActiveRuns();
  const [problem, setProblem] = useState('');
  const what =
    run.kind === 'discover' ? 'Discovering…' : `${verb(run)} ${run.trait_name}`;

  return (
    <div
      className="ui-panel flex flex-wrap items-center gap-sm border-brand-line p-md text-sm"
      role="status"
    >
      <span aria-hidden="true" className="animate-pulse text-brand">
        ●
      </span>
      <span className="min-w-0 flex-1 wrap-anywhere">
        {what} · {elapsed(run.started_at, now)}
        {run.step ? ` · ${stepLabel(run.step)}` : ''}
        {problem ? ` · ${problem}` : ''}
      </span>
      {run.cancelling ? (
        <span className="text-xs text-content-faint">Stopping…</span>
      ) : (
        <button
          type="button"
          className="ui-link text-sm font-semibold"
          onClick={() =>
            void cancel(run.run_id).catch((error: unknown) =>
              setProblem(
                error instanceof Error ? error.message : 'not stopped',
              ),
            )
          }
        >
          Cancel
        </button>
      )}
    </div>
  );
}

// The running indicator, on every page: a stack fixed to the bottom of the
// screen with one row per run going on and a message for each run that
// ended. Fixed, so it stays in view while the page scrolls and nothing on
// the page moves when a run starts or ends.
function RunningIndicator() {
  const { runs, ended, dismiss } = useActiveRuns();
  const navigate = useNavigate();
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (runs.length === 0) {
      return undefined;
    }
    const tick = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, [runs.length]);

  if (runs.length === 0 && ended.length === 0) {
    return null;
  }

  return (
    <>
      {/* Room at the end of the page, so the stack never hides its last line. */}
      <div aria-hidden="true" className="h-24" />
      <div
        className="fixed right-md bottom-md left-md z-40 grid gap-2xs sm:left-auto sm:w-[26rem]"
        aria-live="polite"
      >
        {runs.map((run) => (
          <RunRow key={run.run_id} run={run} now={now} />
        ))}
        {ended.map((run) => {
          const toDraft = endedWithDraft(run);
          return (
            <div
              key={run.info.run_id}
              className="ui-panel flex flex-wrap items-center gap-sm p-md text-sm"
              role="status"
            >
              <p className="min-w-0 flex-1 wrap-anywhere">
                {endedMessage(run)}
              </p>
              {endedWithSavedRun(run) ? (
                <button
                  type="button"
                  className="ui-link text-sm font-semibold"
                  onClick={() => {
                    dismiss(run.info.run_id);
                    navigate(
                      `/curator?open=${encodeURIComponent(run.info.trait_id)}&method=pipeline${
                        toDraft ? '' : '&tab=runs'
                      }`,
                    );
                  }}
                >
                  {toDraft ? 'Open' : 'Open runs'}
                </button>
              ) : null}
              <button
                type="button"
                className="ui-icon-button px-2xs py-2xs text-xs"
                aria-label="Dismiss"
                onClick={() => dismiss(run.info.run_id)}
              >
                ×
              </button>
            </div>
          );
        })}
      </div>
    </>
  );
}

export default RunningIndicator;
