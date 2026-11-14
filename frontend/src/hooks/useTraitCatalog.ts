import { useCallback, useEffect, useRef, useState } from 'react';
import { useAnalysisSession } from '../context/useAnalysisSession';
import { fetchTraitCatalog } from '../services/traitApi';
import type { TraitCatalogSummary } from '../types/api';

function useTraitCatalog() {
  const { catalog } = useAnalysisSession();
  const [traits, setTraits] = useState<TraitCatalogSummary[]>([]);
  const [errorMessage, setErrorMessage] = useState('');
  const [isLoading, setIsLoading] = useState(true);

  const controllerRef = useRef<AbortController | null>(null);

  const loadCatalog = useCallback(async () => {
    controllerRef.current?.abort();

    const controller = new AbortController();
    controllerRef.current = controller;

    setIsLoading(true);
    setErrorMessage('');

    try {
      const data = await fetchTraitCatalog(catalog, controller.signal);

      if (!controller.signal.aborted) {
        setTraits(data);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        console.error('Failed to load trait catalog:', error);
        setErrorMessage('Unable to load the trait catalog. Please try again.');
      }
    } finally {
      if (!controller.signal.aborted) {
        setIsLoading(false);
      }
    }
  }, [catalog]);

  useEffect(() => {
    void loadCatalog();

    return () => {
      controllerRef.current?.abort();
    };
  }, [loadCatalog]);

  return {
    traits,
    errorMessage,
    isLoading,
    retry: loadCatalog,
  };
}

export default useTraitCatalog;
