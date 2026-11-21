import { useCallback, useEffect, useRef, useState } from 'react';
import {
  discoverCuratorSeed,
  fetchCuratorSeeds,
  saveCuratorSeed,
} from '../services/curatorApi';
import type { RunRecord, Seed, Suggestion } from '../types/api';

// The seed form's server side: the saved seeds to start from, one discovery
// run in flight (its suggestions) and saving the form with the ticked ones.
// The page calls `clear` when it shows another trait or form: the
// suggestions, the busy flag and the error belong to the form that asked.
function useCuratorSeed() {
  const [seeds, setSeeds] = useState<Seed[]>([]);
  const [discovery, setDiscovery] = useState<RunRecord | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  // Bumped by `clear`: an answer for an earlier form is dropped.
  const formRef = useRef(0);

  const reload = useCallback(async () => {
    try {
      setSeeds(await fetchCuratorSeeds());
    } catch {
      setSeeds([]);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const clear = useCallback(() => {
    formRef.current += 1;
    setDiscovery(null);
    setIsBusy(false);
    setErrorMessage('');
  }, []);

  const busy = useCallback(
    async <T>(work: () => Promise<T>): Promise<T | null> => {
      const form = formRef.current;
      setIsBusy(true);
      setErrorMessage('');
      try {
        const result = await work();
        return form === formRef.current ? result : null;
      } catch (error) {
        if (form === formRef.current) {
          setErrorMessage(
            error instanceof Error ? error.message : 'The request failed.',
          );
        }
        return null;
      } finally {
        if (form === formRef.current) {
          setIsBusy(false);
        }
      }
    },
    [],
  );

  const discover = useCallback(
    async (seed: Seed) => {
      setDiscovery(null);
      const data = await busy(() => discoverCuratorSeed({ seed, limit: 10 }));
      if (data) {
        setDiscovery(data.run);
      }
      return data;
    },
    [busy],
  );

  const save = useCallback(
    async (seed: Seed, accepted: Suggestion[]) => {
      const saved = await busy(() => saveCuratorSeed({ seed, accepted }));
      // Also when the page moved on meanwhile: the seed may be saved.
      await reload();
      return saved;
    },
    [busy, reload],
  );

  return { seeds, discovery, isBusy, errorMessage, discover, save, clear };
}

export default useCuratorSeed;
