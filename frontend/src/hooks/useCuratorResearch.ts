import { useCallback, useState } from 'react';
import { runCuratorResearch } from '../services/curatorApi';
import type { ResearchRequest, ResearchResponse } from '../types/api';

// The research route is synchronous and can take minutes, so the hook only
// tracks the one run in flight and its record.
function useCuratorResearch() {
  const [isRunning, setIsRunning] = useState(false);
  const [result, setResult] = useState<ResearchResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState('');

  const run = useCallback(async (request: ResearchRequest) => {
    setIsRunning(true);
    setResult(null);
    setErrorMessage('');

    try {
      const data = await runCuratorResearch(request);
      setResult(data);
      return data;
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : 'The research run failed.',
      );
      return null;
    } finally {
      setIsRunning(false);
    }
  }, []);

  return { run, isRunning, result, errorMessage };
}

export default useCuratorResearch;
