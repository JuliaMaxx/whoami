import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchCuratorEntries } from '../services/curatorApi';
import type { EntrySummary } from '../types/api';

function useCuratorEntries() {
  const [entries, setEntries] = useState<EntrySummary[]>([]);
  const [errorMessage, setErrorMessage] = useState('');
  const [isLoading, setIsLoading] = useState(true);

  const controllerRef = useRef<AbortController | null>(null);

  const loadEntries = useCallback(async () => {
    controllerRef.current?.abort();

    const controller = new AbortController();
    controllerRef.current = controller;

    setIsLoading(true);
    setErrorMessage('');

    try {
      const data = await fetchCuratorEntries(controller.signal);

      if (!controller.signal.aborted) {
        setEntries(data);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        setErrorMessage(
          error instanceof Error
            ? error.message
            : 'The curator entries could not be loaded.',
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setIsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadEntries();

    return () => {
      controllerRef.current?.abort();
    };
  }, [loadEntries]);

  return {
    entries,
    errorMessage,
    isLoading,
    reload: loadEntries,
  };
}

export default useCuratorEntries;
