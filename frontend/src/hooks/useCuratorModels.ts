import { useCallback, useEffect, useState } from 'react';
import { fetchCuratorModels } from '../services/curatorApi';
import type { ModelInfo } from '../types/api';

// The models the curator can draft with. Checking them asks every model
// server, so the list loads once and again only on request.
function useCuratorModels() {
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    fetchCuratorModels(controller.signal)
      .then((data) => {
        setModels(data);
        setErrorMessage('');
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setErrorMessage(
            error instanceof Error
              ? error.message
              : 'The model list could not be loaded.',
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [attempt]);

  const reload = useCallback(() => {
    setIsLoading(true);
    setAttempt((count) => count + 1);
  }, []);

  return { models, isLoading, errorMessage, reload };
}

export default useCuratorModels;
