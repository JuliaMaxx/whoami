import { useCallback, useEffect, useRef, useState } from 'react';
import { useAnalysisSession } from '../context/useAnalysisSession';
import { analyzeDnaFile } from '../services/traitApi';
import type { TraitAnalysisSummary, UploadSummary } from '../types/api';

function useTraitOverview(file: File | null) {
  const { catalog } = useAnalysisSession();
  const [traits, setTraits] = useState<TraitAnalysisSummary[]>([]);
  const [upload, setUpload] = useState<UploadSummary | null>(null);
  const [errorMessage, setErrorMessage] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  const controllerRef = useRef<AbortController | null>(null);

  const loadTraits = useCallback(async () => {
    controllerRef.current?.abort();

    if (!file) {
      controllerRef.current = null;
      setTraits([]);
      setUpload(null);
      setErrorMessage('');
      setIsLoading(false);
      return;
    }

    const controller = new AbortController();
    controllerRef.current = controller;

    setIsLoading(true);
    setErrorMessage('');

    try {
      const data = await analyzeDnaFile(file, catalog, controller.signal);

      if (!controller.signal.aborted) {
        setTraits(data.traits);
        setUpload(data.upload);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        console.error('Failed to analyze DNA file:', error);
        setTraits([]);
        setUpload(null);
        setErrorMessage(
          error instanceof Error && error.message
            ? `Unable to analyze your DNA file. ${error.message}`
            : 'Unable to analyze your DNA file. Please try again.',
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setIsLoading(false);
        controllerRef.current = null;
      }
    }
  }, [file, catalog]);

  useEffect(() => {
    void loadTraits();

    return () => {
      controllerRef.current?.abort();
    };
  }, [loadTraits]);

  return {
    traits,
    upload,
    errorMessage,
    isLoading,
    retry: loadTraits,
  };
}

export default useTraitOverview;
