import { useEffect, useState } from 'react';

import { previewEntry } from '../services/curatorApi';
import type { PreviewRequest, PreviewResponse } from '../types/api';

const DEBOUNCE_MS = 700;

export type LivePreview = {
  preview: PreviewResponse | null;
  errorMessage: string;
  isLoading: boolean;
};

// The public pages of the entry as the editor holds it, saved or not: asked
// for again 0.7 s after the last edit. A half-written manual draft comes back
// with what is still missing (and no pages while it lacks markers or rules).
// `owner` names the entry ("drafts/earwax"): an answer for another entry is
// never shown, so a switch does not show the previous entry for a moment.
function useLivePreview(
  request: PreviewRequest | null,
  owner: string,
): LivePreview {
  const [answer, setAnswer] = useState<{
    owner: string;
    preview: PreviewResponse | null;
    errorMessage: string;
  }>({ owner: '', preview: null, errorMessage: '' });
  const [isLoading, setIsLoading] = useState(false);
  // The request as text: a new object with the same content asks nothing.
  const body = request ? JSON.stringify(request) : '';

  useEffect(() => {
    if (!body) {
      return undefined;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setIsLoading(true);
      previewEntry(JSON.parse(body) as PreviewRequest, controller.signal)
        .then((data) => {
          setAnswer({ owner, preview: data, errorMessage: '' });
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            setAnswer((current) => ({
              owner,
              preview: current.owner === owner ? current.preview : null,
              errorMessage:
                error instanceof Error ? error.message : 'No preview.',
            }));
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setIsLoading(false);
          }
        });
    }, DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
      setIsLoading(false);
    };
  }, [body, owner]);

  const mine = body !== '' && answer.owner === owner;
  return {
    preview: mine ? answer.preview : null,
    errorMessage: mine ? answer.errorMessage : '',
    isLoading,
  };
}

export default useLivePreview;
