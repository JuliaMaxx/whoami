import { useEffect, useId, useRef, useState } from 'react';

import type { PlaceInput } from '../../utils/entryFields';
import Button from '../Button';
import Dropdown from '../Dropdown';
import TextArea from '../TextArea';

const supportOptions: { value: PlaceInput['support']; label: string }[] = [
  { value: 'context', label: 'Context' },
  { value: 'supports', label: 'Supports' },
  { value: 'contradicts', label: 'Contradicts' },
];

type Props = {
  sources: { id: string; name: string }[];
  // The place being changed; absent for a new one.
  initial?: PlaceInput;
  saveLabel: string;
  onSave: (place: PlaceInput) => void;
  onCancel: () => void;
};

// A place in a source: which source, where (page, table…), the exact words
// if any, what it says, and whether it supports, contradicts or only gives
// context. Used for a new place and to change one the curator wrote.
export function PlaceForm({
  sources,
  initial,
  saveLabel,
  onSave,
  onCancel,
}: Props) {
  const ids = useId();
  const [place, setPlace] = useState<PlaceInput>(
    initial ?? {
      source_id: sources[0]?.id ?? '',
      locator: '',
      quote: '',
      statement: '',
      support: 'context',
    },
  );
  const ready = Boolean(
    place.source_id && place.locator.trim() && place.statement.trim(),
  );

  return (
    <div className="grid gap-sm rounded-sm border border-border p-sm">
      <label htmlFor={`${ids}-source`} className="ui-filter-label">
        <span>Source</span>
      </label>
      <Dropdown
        id={`${ids}-source`}
        value={place.source_id}
        onChange={(value) => setPlace({ ...place, source_id: value })}
        options={sources.map((source) => ({
          value: source.id,
          label: source.name,
        }))}
      />
      <label className="ui-filter-label">
        <span>Where (page, section, table, figure…) · required</span>
        <input
          className="ui-search-input font-normal"
          value={place.locator}
          placeholder="e.g. Table 1"
          onChange={(event) =>
            setPlace({ ...place, locator: event.target.value })
          }
        />
      </label>
      <label className="ui-filter-label">
        <span>Quote (exact words, optional)</span>
        <TextArea
          rows={2}
          value={place.quote}
          onChange={(value) => setPlace({ ...place, quote: value })}
        />
      </label>
      <label className="ui-filter-label">
        <span>Says (what this place states) · required</span>
        <TextArea
          rows={2}
          value={place.statement}
          onChange={(value) => setPlace({ ...place, statement: value })}
        />
      </label>
      <label htmlFor={`${ids}-support`} className="ui-filter-label">
        <span>Kind</span>
      </label>
      <Dropdown
        id={`${ids}-support`}
        value={place.support}
        onChange={(value) => setPlace({ ...place, support: value })}
        options={supportOptions}
      />
      <p className="ui-detail-note">
        Supports or contradicts counts in the public “Reported in N studies”
        note; context does not.
      </p>
      <div className="flex flex-wrap justify-end gap-sm">
        <Button variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          disabled={!ready}
          onClick={() =>
            onSave({
              ...place,
              locator: place.locator.trim(),
              quote: place.quote.trim(),
              statement: place.statement.trim(),
            })
          }
        >
          {saveLabel}
        </Button>
      </div>
    </div>
  );
}

// The same form on its own, over the page (the Evidence tab's ✎).
export function PlaceDialog({ title, ...props }: Props & { title: string }) {
  const ids = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const cancelRef = useRef(props.onCancel);
  useEffect(() => {
    cancelRef.current = props.onCancel;
  });
  useEffect(() => {
    dialogRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        cancelRef.current();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  return (
    <div className="ui-modal-backdrop">
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${ids}-title`}
        tabIndex={-1}
        className="ui-search-modal mt-0 max-h-[calc(100vh-4rem)] overflow-y-auto outline-none"
      >
        <h2
          id={`${ids}-title`}
          className="mb-sm text-lg font-semibold text-content"
        >
          {title}
        </h2>
        <PlaceForm {...props} />
      </div>
    </div>
  );
}
