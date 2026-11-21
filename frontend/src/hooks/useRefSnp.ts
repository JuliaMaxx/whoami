import { useEffect, useState } from 'react';
import { fetchRefSnp } from '../services/curatorApi';
import type { RefSnpInfo } from '../types/api';

type Lookup = { rsid: string; info: RefSnpInfo | null; errorMessage: string };

// dbSNP's record of the effect's marker: its gene, its alleles and the pair
// each letter gives. Looked up again whenever the marker changes; an answer
// for an earlier marker is never shown.
function useRefSnp(rsid: string) {
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const valid = /^rs\d+$/.test(rsid);

  useEffect(() => {
    if (!valid) {
      return;
    }
    const controller = new AbortController();
    fetchRefSnp(rsid, controller.signal)
      .then((info) => setLookup({ rsid, info, errorMessage: '' }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setLookup({
            rsid,
            info: null,
            errorMessage:
              error instanceof Error ? error.message : 'dbSNP lookup failed.',
          });
        }
      });
    return () => controller.abort();
  }, [rsid, valid]);

  const current = valid && lookup?.rsid === rsid ? lookup : null;
  return {
    info: current?.info ?? null,
    errorMessage: current?.errorMessage ?? '',
    isLoading: valid && current === null,
  };
}

export default useRefSnp;
