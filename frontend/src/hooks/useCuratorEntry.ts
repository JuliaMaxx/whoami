import { useCallback, useEffect, useRef, useState } from 'react';
import {
  CuratorApiError,
  fetchCuratorEntry,
  saveCuratorEntry,
} from '../services/curatorApi';
import type { EntryDetail, EntryLocation, TraitEntry } from '../types/api';

export type EntryRef = { location: EntryLocation; traitId: string };

export type EntryUpdate = (entry: TraitEntry) => TraitEntry;

// Loads the selected entry and keeps a local copy of its `entry` for editing.
// Save sends that copy and replaces the whole detail with the backend's answer.
function useCuratorEntry(selected: EntryRef | null) {
  const location = selected?.location ?? null;
  const traitId = selected?.traitId ?? null;

  const [detail, setDetail] = useState<EntryDetail | null>(null);
  const [draft, setDraft] = useState<TraitEntry | null>(null);
  const [isDirty, setIsDirty] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [saveErrors, setSaveErrors] = useState<string[]>([]);

  const controllerRef = useRef<AbortController | null>(null);
  const selectionRef = useRef<string | null>(null);

  const replaceDetail = useCallback((next: EntryDetail | null) => {
    setDetail(next);
    setDraft(next ? next.entry : null);
    setIsDirty(false);
    setSaveErrors([]);
  }, []);

  const loadEntry = useCallback(async () => {
    controllerRef.current?.abort();
    selectionRef.current =
      location && traitId ? `${location}/${traitId}` : null;

    if (!location || !traitId) {
      controllerRef.current = null;
      replaceDetail(null);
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

  const updateDraft = useCallback((update: EntryUpdate) => {
    setDraft((current) => (current ? update(current) : current));
    setIsDirty(true);
  }, []);

  const save = useCallback(async () => {
    if (!location || !traitId || !draft) {
      return null;
    }

    const target = `${location}/${traitId}`;
    setIsSaving(true);
    setSaveErrors([]);

    try {
      const data = await saveCuratorEntry(location, traitId, draft);

      // The curator may have picked another entry while the save was running.
      if (selectionRef.current === target) {
        replaceDetail(data);
      }
      return data;
    } catch (error) {
      if (selectionRef.current === target) {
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
  }, [location, traitId, draft, replaceDetail]);

  return {
    detail,
    draft,
    isDirty,
    errorMessage,
    isLoading,
    isSaving,
    saveErrors,
    updateDraft,
    save,
    reload: loadEntry,
  };
}

export default useCuratorEntry;
