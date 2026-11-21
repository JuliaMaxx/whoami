import { createContext, useContext } from 'react';

import type { ActiveRunInfo, RunRecord } from '../types/api';

// A run that ended while the page was following it, with its final record
// (null when it could not be read), for the "draft ready" message.
export type EndedRun = {
  info: ActiveRunInfo;
  record: RunRecord | null;
};

export type ActiveRuns = {
  // The runs going on in the API now, oldest first.
  runs: ActiveRunInfo[];
  // Runs that ended since the page loaded, newest first, until dismissed.
  ended: EndedRun[];
  // Counts up whenever a run ends, so lists can reload.
  endedCount: number;
  dismiss: (runId: string) => void;
  cancel: (runId: string) => Promise<void>;
  // Ask again now (after starting a run, so its indicator shows at once).
  refresh: () => void;
};

const idle: ActiveRuns = {
  runs: [],
  ended: [],
  endedCount: 0,
  dismiss: () => undefined,
  cancel: async () => undefined,
  refresh: () => undefined,
};

export const ActiveRunsContext = createContext<ActiveRuns>(idle);

export function useActiveRuns() {
  return useContext(ActiveRunsContext);
}
