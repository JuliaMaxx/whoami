import { useCallback, useEffect, useRef, useState } from 'react';

import {
  CuratorApiError,
  cancelRun,
  fetchActiveRuns,
  fetchRun,
} from '../services/curatorApi';
import type { ActiveRunInfo } from '../types/api';
import type { WithChildren } from '../types/react';
import { ActiveRunsContext, type EndedRun } from './ActiveRunsContext';
import { useConfirm } from './ConfirmContext';

const POLL_MS = 5000;

// Follows the pipeline runs going on in the API by asking every 5 seconds,
// so a run started before a reload (or in another tab) is still shown. When
// a run leaves the list, its final record is read once for the message. The
// browser tab title gets a "●" while anything runs. Without the curator
// (404) it stops asking.
export function ActiveRunsProvider({ children }: WithChildren) {
  const [runs, setRuns] = useState<ActiveRunInfo[]>([]);
  const [ended, setEnded] = useState<EndedRun[]>([]);
  const [endedCount, setEndedCount] = useState(0);
  // Cancelled run folders are removed before the final poll can read them.
  const cancelRequested = useRef(new Set<string>());
  // Asks again at once; set by the polling effect below.
  const pollNow = useRef<() => void>(() => undefined);

  useEffect(() => {
    let known = new Map<string, ActiveRunInfo>();
    let timer: number | undefined;
    // Each poll takes a number; only the newest one schedules the next, so
    // asking again during a poll never starts a second loop.
    let latest = 0;

    async function poll() {
      window.clearTimeout(timer);
      const mine = ++latest;
      const again = () => {
        if (mine === latest) {
          timer = window.setTimeout(() => void poll(), POLL_MS);
        }
      };
      let next: ActiveRunInfo[];
      try {
        next = await fetchActiveRuns();
      } catch (error) {
        if (error instanceof CuratorApiError && error.status === 404) {
          pollNow.current = () => undefined; // the curator is off
          return;
        }
        again(); // the API is down for a moment: keep the last list
        return;
      }
      if (mine !== latest) {
        return;
      }
      const now = new Set(next.map((run) => run.run_id));
      const gone = [...known.values()].filter((run) => !now.has(run.run_id));
      known = new Map(next.map((run) => [run.run_id, run]));
      setRuns(next);
      if (gone.length > 0) {
        setEndedCount((count) => count + gone.length);
        const fetched = await Promise.all(
          gone.map((info) =>
            fetchRun(info.run_id)
              .then((record) => ({ info, record }))
              .catch(() => ({ info, record: null })),
          ),
        );
        const records = fetched.map(({ info, record }) => {
          const cancelling =
            info.cancelling || cancelRequested.current.has(info.run_id);
          cancelRequested.current.delete(info.run_id);
          return { info: { ...info, cancelling }, record };
        });
        setEnded((current) => [...records.reverse(), ...current].slice(0, 3));
      }
      again();
    }

    pollNow.current = () => void poll();
    void poll();
    return () => {
      latest += 1; // an answer still on its way schedules nothing
      window.clearTimeout(timer);
      pollNow.current = () => undefined;
    };
  }, []);

  useEffect(() => {
    const base = document.title.replace(/^● /, '');
    document.title = runs.length > 0 ? `● ${base}` : base;
  }, [runs.length]);

  // After starting a run: the API lists it once its worker thread started.
  const refresh = useCallback(() => {
    window.setTimeout(() => pollNow.current(), 600);
  }, []);

  // Asks first: a run takes minutes and a stopped one writes no draft.
  const confirm = useConfirm();
  const cancel = useCallback(
    async (runId: string) => {
      const run = runs.find((item) => item.run_id === runId);
      const question =
        run?.kind === 'discover'
          ? `Stop discovering for ${run.trait_name}? Its suggestions are lost.`
          : `Stop the run of ${run?.trait_name ?? 'this trait'}? No draft is written.`;
      const stop = await confirm({
        title: question,
        confirmLabel: 'Stop it',
        cancelLabel: 'Keep running',
        danger: true,
      });
      if (!stop) {
        return;
      }
      await cancelRun(runId);
      cancelRequested.current.add(runId);
      setRuns((current) =>
        current.map((item) =>
          item.run_id === runId ? { ...item, cancelling: true } : item,
        ),
      );
      // The run may have disappeared during the cancellation request.
      setEnded((current) =>
        current.map((item) =>
          item.info.run_id === runId
            ? { ...item, info: { ...item.info, cancelling: true } }
            : item,
        ),
      );
    },
    [runs, confirm],
  );

  const dismiss = useCallback((runId: string) => {
    cancelRequested.current.delete(runId);
    setEnded((current) => current.filter((run) => run.info.run_id !== runId));
  }, []);

  return (
    <ActiveRunsContext.Provider
      value={{ runs, ended, endedCount, dismiss, cancel, refresh }}
    >
      {children}
    </ActiveRunsContext.Provider>
  );
}
