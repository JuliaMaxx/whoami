import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CuratorApiError,
  fetchCuratorEntry,
  isEntryChangedError,
  saveCuratorEntry,
  saveManualDraft,
} from '../services/curatorApi';
import type {
  CatalogName,
  EntryDetail,
  EntryLocation,
  TraitEntry,
} from '../types/api';
import { type ManualDraft, normalizeDraft } from '../utils/manualDraft';

export type EntryRef = {
  location: EntryLocation;
  traitId: string;
  method?: CatalogName | null;
};

export type EntryUpdate = (entry: TraitEntry) => TraitEntry;
export type ManualUpdate = (draft: ManualDraft) => ManualDraft;

// JSON with the keys in a fixed order, so an edit put back to the saved
// value compares equal however the objects were rebuilt.
function stableJson(value: unknown): string {
  return JSON.stringify(value, (_key, item: unknown) =>
    item && typeof item === 'object' && !Array.isArray(item)
      ? Object.fromEntries(
          Object.entries(item as Record<string, unknown>).sort(([a], [b]) =>
            a < b ? -1 : a > b ? 1 : 0,
          ),
        )
      : item,
  );
}

function refKey(
  location: EntryLocation | null,
  traitId: string | null,
  method?: CatalogName | null,
) {
  return location && traitId
    ? `${location}/${location === 'drafts' ? (method ?? 'legacy') : ''}/${traitId}`
    : null;
}

// Loads the selected entry and keeps a local copy of its `entry` for editing.
// Save sends that copy and replaces the whole detail with the backend's answer.
// The detail, draft and dirty flag belong to the entry they were loaded for:
// while another entry is selected and loading, the hook reports none of them,
// so a save or an approval can never reach the newly selected location with
// the previous entry's text. A save sends the content hash of the loaded
// detail; when the file changed on disk since, the backend refuses it and
// `isStale` asks the page to offer a reload. A manual entry is edited in its
// draft form (`manual`), which a draft may save half-written; a pipeline
// entry as the entry itself (`draft`).
function useCuratorEntry(selected: EntryRef | null) {
  const location = selected?.location ?? null;
  const traitId = selected?.traitId ?? null;
  const method = selected?.method ?? null;
  const selectedKey = refKey(location, traitId, method);

  const [detail, setDetail] = useState<EntryDetail | null>(null);
  const [draft, setDraft] = useState<TraitEntry | null>(null);
  const [manual, setManual] = useState<ManualDraft | null>(null);
  const [isDirty, setIsDirty] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [saveErrors, setSaveErrors] = useState<string[]>([]);
  const [isStale, setIsStale] = useState(false);
  // Counts loads from disk (not saves): the editor is keyed by it, so it
  // starts afresh on a reload and keeps its folds and focus across a save.
  const [version, setVersion] = useState(0);

  const controllerRef = useRef<AbortController | null>(null);
  const selectionRef = useRef<string | null>(null);
  // Counts local edits, to tell whether any came in while a save ran.
  const editsRef = useRef(0);

  const replaceDetail = useCallback((next: EntryDetail | null) => {
    setDetail(next);
    setDraft(next && !next.draft ? next.entry : null);
    setManual(next?.draft ? normalizeDraft(next.draft) : null);
    setIsDirty(false);
    setSaveErrors([]);
    setIsStale(false);
  }, []);

  const loadEntry = useCallback(async () => {
    controllerRef.current?.abort();
    const key = refKey(location, traitId, method);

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
        method,
        controller.signal,
      );

      if (!controller.signal.aborted) {
        replaceDetail(data);
        setVersion((value) => value + 1);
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
  }, [location, traitId, method, replaceDetail]);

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
    refKey(
      detail.summary.location,
      detail.summary.trait_id,
      detail.summary.method,
    ) === selectedKey
      ? detail
      : null;

  // Unsaved means different from the saved file: typing a field back to
  // what it was leaves nothing to save.
  const savedJson = useMemo(
    () =>
      current
        ? stableJson(
            current.draft ? normalizeDraft(current.draft) : current.entry,
          )
        : '',
    [current],
  );
  const editedJson = useMemo(
    () => (isDirty ? stableJson(manual ?? draft) : ''),
    [isDirty, manual, draft],
  );
  const changed = isDirty && editedJson !== savedJson;

  const updateDraft = useCallback((update: EntryUpdate) => {
    editsRef.current += 1;
    setDraft((value) => (value ? update(value) : value));
    setIsDirty(true);
  }, []);

  const updateManual = useCallback((update: ManualUpdate) => {
    editsRef.current += 1;
    setManual((value) => (value ? update(value) : value));
    setIsDirty(true);
  }, []);

  const save = useCallback(async () => {
    if (!current || (!draft && !manual)) {
      return null;
    }

    // The location of the loaded detail, never just the current selection.
    const { location: savedLocation, trait_id: savedId } = current.summary;
    const target = refKey(savedLocation, savedId, current.summary.method);
    const editsAtStart = editsRef.current;
    setIsSaving(true);
    setSaveErrors([]);
    setIsStale(false);

    try {
      const data = manual
        ? await saveManualDraft(
            savedLocation,
            savedId,
            manual,
            current.content_sha256,
            current.summary.method,
          )
        : await saveCuratorEntry(
            savedLocation,
            savedId,
            draft as TraitEntry,
            current.content_sha256,
            current.summary.method,
          );

      // The curator may have picked another entry while the save was running.
      if (selectionRef.current === target) {
        if (editsRef.current === editsAtStart) {
          replaceDetail(data);
        } else {
          // Edits typed during the save stay, unsaved, on top of the new
          // file (whose hash the next save sends).
          setDetail(data);
        }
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
  }, [current, draft, manual, replaceDetail]);

  return {
    detail: current,
    draft: current ? draft : null,
    manual: current ? manual : null,
    isDirty: current ? changed : false,
    errorMessage,
    isLoading,
    isSaving,
    saveErrors,
    isStale: current ? isStale : false,
    version,
    updateDraft,
    updateManual,
    save,
    reload: loadEntry,
  };
}

export default useCuratorEntry;
