import { useCallback, useEffect, useState } from 'react';
import { CuratorApiError, fetchCuratorStatus } from '../services/curatorApi';
import type { CuratorStatus } from '../types/api';

// 'off' is the backend's 404 (the curator routes are not mounted); any other
// failure is 'error', so a server that is down does not read as "turned off".
export type CuratorAvailability = 'loading' | 'on' | 'off' | 'error';

function useCuratorStatus() {
  const [status, setStatus] = useState<CuratorStatus | null>(null);
  const [availability, setAvailability] =
    useState<CuratorAvailability>('loading');
  const [errorMessage, setErrorMessage] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    fetchCuratorStatus(controller.signal)
      .then((data) => {
        setStatus(data);
        setAvailability('on');
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return;
        }

        setStatus(null);

        if (error instanceof CuratorApiError && error.status === 404) {
          setAvailability('off');
          return;
        }

        setAvailability('error');
        setErrorMessage(
          error instanceof Error
            ? error.message
            : 'The curator status could not be loaded.',
        );
      });

    return () => {
      controller.abort();
    };
  }, [attempt]);

  const retry = useCallback(() => {
    setAvailability('loading');
    setErrorMessage('');
    setAttempt((count) => count + 1);
  }, []);

  // Updates the counts after a save, an approval or a research run. A failed
  // refresh keeps the last status: the workbench (and its unsaved edits) must
  // not be swapped for an error panel because one background request failed.
  const refresh = useCallback(async () => {
    try {
      setStatus(await fetchCuratorStatus());
    } catch {
      // The next refresh or a page reload tries again.
    }
  }, []);

  return {
    status,
    availability,
    errorMessage,
    retry,
    refresh,
  };
}

export default useCuratorStatus;
