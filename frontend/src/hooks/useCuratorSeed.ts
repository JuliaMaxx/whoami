import { useCallback, useEffect, useState } from 'react';
import {
  discoverCuratorSeed,
  fetchCuratorSeeds,
  saveCuratorSeed,
} from '../services/curatorApi';
import type { RunRecord, Seed, Suggestion } from '../types/api';

// The seed form's server side: the saved seeds to start from, one discovery
// run in flight (its suggestions) and saving the form with the ticked ones.
function useCuratorSeed() {
  const [seeds, setSeeds] = useState<Seed[]>([]);
  const [discovery, setDiscovery] = useState<RunRecord | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');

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

  const busy = useCallback(
    async <T>(work: () => Promise<T>): Promise<T | null> => {
      setIsBusy(true);
      setErrorMessage('');
      try {
        return await work();
      } catch (error) {
        setErrorMessage(
          error instanceof Error ? error.message : 'The request failed.',
        );
        return null;
      } finally {
        setIsBusy(false);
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
      if (saved) {
        await reload();
      }
      return saved;
    },
    [busy, reload],
  );

  return { seeds, discovery, isBusy, errorMessage, discover, save };
}

export default useCuratorSeed;
