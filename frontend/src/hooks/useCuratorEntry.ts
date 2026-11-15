import { useCallback, useEffect, useRef, useState } from 'react';
import {
  CuratorApiError,
  fetchCuratorEntry,
  isEntryChangedError,
  saveCuratorEntry,
} from '../services/curatorApi';
import type { EntryDetail, EntryLocation, TraitEntry } from '../types/api';

export type EntryRef = { location: EntryLocation; traitId: string };

export type EntryUpdate = (entry: TraitEntry) => TraitEntry;

function refKey(location: EntryLocation | null, traitId: string | null) {
  return location && traitId ? `${location}/${traitId}` : null;
}

// Loads the selected entry and keeps a local copy of its `entry` for editing.
// Save sends that copy and replaces the whole detail with the backend's answer.
// The detail, draft and dirty flag belong to the entry they were loaded for:
// while another entry is selected and loading, the hook reports none of them,
// so a save or an approval can never reach the newly selected location with
// the previous entry's text. A save sends the content hash of the loaded
// detail; when the file changed on disk since, the backend refuses it and
// `isStale` asks the page to offer a reload.
function useCuratorEntry(selected: EntryRef | null) {
  const location = selected?.location ?? null;
  const traitId = selected?.traitId ?? null;
  const selectedKey = refKey(location, traitId);

  const [detail, setDetail] = useState<EntryDetail | null>(null);
  const [draft, setDraft] = useState<TraitEntry | null>(null);
  const [isDirty, setIsDirty] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [saveErrors, setSaveErrors] = useState<string[]>([]);
  const [isStale, setIsStale] = useState(false);

  const controllerRef = useRef<AbortController | null>(null);
  const selectionRef = useRef<string | null>(null);

  const replaceDetail = useCallback((next: EntryDetail | null) => {
    setDetail(next);
    setDraft(next ? next.entry : null);
    setIsDirty(false);
    setSaveErrors([]);
    setIsStale(false);
  }, []);

  const loadEntry = useCallback(async () => {
    controllerRef.current?.abort();
    const key = refKey(location, traitId);

    // A different entry: drop the previous one at once instead of showing
    // (and saving) it until the new answer arrives.
    if (selectionRef.current !== key) {
      replaceDetail(null);
    }
    selectionRef.current = key;

    if (!location || !traitId) {
      controllerRef.current = null;
      setErrorMessage('');
      setIsLoading(false);
      return;
    }

    const controller = new AbortController();
    controllerRef.current = controller;

    setIsLoading(true);
    setErrorMessage('');

    try {
      const data = await fetchCuratorEntry(
        location,
        traitId,
        controller.signal,
      );

      if (!controller.signal.aborted) {
        replaceDetail(data);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        replaceDetail(null);
        setErrorMessage(
          error instanceof Error
            ? error.message
            : 'The entry could not be loaded.',
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setIsLoading(false);
      }
    }
  }, [location, traitId, replaceDetail]);

  useEffect(() => {
    void loadEntry();

    return () => {
      controllerRef.current?.abort();
    };
  }, [loadEntry]);

  // Between a selection change and the effect above, state may still hold
  // the previous entry; it only counts when it describes the selection.
  const current =
    detail &&
    refKey(detail.summary.location, detail.summary.trait_id) === selectedKey
      ? detail
      : null;

  const updateDraft = useCallback((update: EntryUpdate) => {
    setDraft((value) => (value ? update(value) : value));
    setIsDirty(true);
  }, []);

  const save = useCallback(async () => {
    if (!current || !draft) {
      return null;
    }

    // The location of the loaded detail, never just the current selection.
    const { location: savedLocation, trait_id: savedId } = current.summary;
    const target = refKey(savedLocation, savedId);
    setIsSaving(true);
    setSaveErrors([]);
    setIsStale(false);

    try {
      const data = await saveCuratorEntry(
        savedLocation,
        savedId,
        draft,
        current.content_sha256,
      );

      // The curator may have picked another entry while the save was running.
      if (selectionRef.current === target) {
        replaceDetail(data);
      }
      return data;
    } catch (error) {
      if (selectionRef.current === target) {
        setIsStale(isEntryChangedError(error));
        setSaveErrors(
          error instanceof CuratorApiError && error.details.length > 0
            ? error.details
            : [
                error instanceof Error
                  ? error.message
                  : 'The entry could not be saved.',
              ],
        );
      }
      return null;
    } finally {
      setIsSaving(false);
    }
  }, [current, draft, replaceDetail]);

  return {
    detail: current,
    draft: current ? draft : null,
    isDirty: current ? isDirty : false,
    errorMessage,
    isLoading,
    isSaving,
    saveErrors,
    isStale: current ? isStale : false,
    updateDraft,
    save,
    reload: loadEntry,
  };
}

export default useCuratorEntry;
