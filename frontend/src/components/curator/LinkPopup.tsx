import { useEffect, useId, useRef, useState } from 'react';

import Button from '../Button';
import Dropdown from '../Dropdown';
import TextArea from '../TextArea';

export type Support = 'supports' | 'contradicts' | 'context';

export type NewPlace = {
  source_id: string;
  locator: string;
  quote: string;
  statement: string;
  support: Support;
};

type Choice = { id: string; name: string };

type Props = {
  label: string;
  // The field path, e.g. "markers.rs671.genotypes.AG.meaning".
  path: string;
  // Linked now: id and a short name ("S2 whole source", "F1 S1 · Table 1").
  linked: Choice[];
  sources: Choice[];
  findings: Choice[];
  onUnlink: (id: string) => void;
  onLinkSource: (id: string) => void;
  onLinkFinding: (id: string) => void;
  // Creates a finding (a place in a source) and links it.
  onLinkPlace: (place: NewPlace) => void;
  onClose: () => void;
  // A manual draft with no source yet: takes the curator to its Sources.
  onAddSource?: () => void;
};

type Mode = 'source' | 'place' | 'finding';

const supportOptions: { value: Support; label: string }[] = [
  { value: 'context', label: 'Context' },
  { value: 'supports', label: 'Supports' },
  { value: 'contradicts', label: 'Contradicts' },
];

// Links one field to a whole source, to a place in a source (stored as a
// finding: where, an optional verbatim quote, what it says, and whether it
// supports, contradicts or only gives context), or to a place already
// linked elsewhere.
function LinkPopup({
  label,
  path,
  linked,
  sources,
  findings,
  onUnlink,
  onLinkSource,
  onLinkFinding,
  onLinkPlace,
  onClose,
  onAddSource,
}: Props) {
  const ids = useId();
  const [mode, setMode] = useState<Mode>(
    sources.length > 0 ? 'place' : 'source',
  );
  const [sourceId, setSourceId] = useState(sources[0]?.id ?? '');
  const [findingId, setFindingId] = useState(findings[0]?.id ?? '');
  const [place, setPlace] = useState<NewPlace>({
    source_id: sources[0]?.id ?? '',
    locator: '',
    quote: '',
    statement: '',
    support: 'context',
  });
  const dialogRef = useRef<HTMLDivElement>(null);
  // The page re-renders while the popup is open (run polling, the preview);
  // the latest onClose is read from here so the effect below runs once.
  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
  });

  // Focus moves into the dialog once, Tab stays inside it, and on close
  // focus goes back to the 🔗 button that opened it.
  useEffect(() => {
    const opener =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    dialogRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      const dialog = dialogRef.current;
      if (event.key === 'Escape') {
        closeRef.current();
      } else if (event.key === 'Tab' && dialog) {
        const focusable = Array.from(
          dialog.querySelectorAll<HTMLElement>(
            'button:not([disabled]), input:not([disabled]), textarea, [tabindex="0"]',
          ),
        );
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        const active = document.activeElement;
        if (event.shiftKey && (active === first || active === dialog)) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && active === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      opener?.focus({ preventScroll: true });
    };
  }, []);

  const canLink =
    mode === 'source'
      ? Boolean(sourceId)
      : mode === 'finding'
        ? Boolean(findingId)
        : Boolean(
            place.source_id && place.locator.trim() && place.statement.trim(),
          );

  // Something is typed for a new place: closing would lose it.
  const typed = Boolean(
    place.locator.trim() || place.quote.trim() || place.statement.trim(),
  );

  function link() {
    if (!canLink) {
      return;
    }
    if (mode === 'source') {
      onLinkSource(sourceId);
    } else if (mode === 'finding') {
      onLinkFinding(findingId);
    } else {
      onLinkPlace({
        ...place,
        locator: place.locator.trim(),
        quote: place.quote.trim(),
        statement: place.statement.trim(),
      });
    }
    onClose();
  }

  const sourceOptions = sources.map((source) => ({
    value: source.id,
    label: source.name,
  }));
  const radio = (value: Mode, text: string, disabled = false) => (
    <label
      className={`flex items-center gap-2xs text-sm ${disabled ? 'text-content-faint' : 'text-content'}`}
    >
      <input
        type="radio"
        name={`${ids}-mode`}
        className="ui-radio"
        checked={mode === value}
        disabled={disabled}
        onChange={() => setMode(value)}
      />
      {text}
    </label>
  );

  return (
    <div
      className="ui-modal-backdrop"
      onPointerDown={(event) => {
        // A stray tap outside never throws away a place being typed.
        if (event.target === event.currentTarget && !typed) {
          onClose();
        }
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${ids}-title`}
        tabIndex={-1}
        className="ui-search-modal mt-0 max-h-[calc(100vh-4rem)] overflow-y-auto outline-none"
      >
        <h2 id={`${ids}-title`} className="text-lg font-semibold text-content">
          Links for “{label}”
        </h2>
        {/* Which "Meaning" or "Title": the field's place in the entry. */}
        <p className="ui-detail-note font-mono wrap-anywhere">{path}</p>
        <div className="mt-sm flex flex-wrap items-center gap-2xs">
          <span className="ui-detail-note">Linked:</span>
          {linked.length === 0 ? (
            <span className="ui-detail-note">nothing yet</span>
          ) : (
            linked.map((item) => (
              <span
                key={item.id}
                className="ui-pill flex items-center gap-2xs py-4xs text-xs"
              >
                {item.name}
                <button
                  type="button"
                  className="text-content-faint hover:text-content"
                  aria-label={`Remove the link to ${item.name}`}
                  onClick={() => onUnlink(item.id)}
                >
                  ×
                </button>
              </span>
            ))
          )}
        </div>

        {sources.length === 0 ? (
          <div className="ui-panel-accent mt-md flex flex-wrap items-center justify-between gap-sm text-sm">
            <p>Add a source first (in Sources); then link fields to it.</p>
            {onAddSource ? (
              <Button variant="secondary" onClick={onAddSource}>
                Go to Sources
              </Button>
            ) : null}
          </div>
        ) : (
          <fieldset className="mt-md grid gap-sm">
            <legend className="sr-only">Link to</legend>
            {radio('source', 'Whole source')}
            {mode === 'source' ? (
              <Dropdown
                ariaLabel="Source"
                value={sourceId}
                onChange={setSourceId}
                options={sourceOptions}
              />
            ) : null}
            {radio('place', 'Place in a source')}
            {mode === 'place' ? (
              <div className="grid gap-sm rounded-sm border border-border p-sm">
                <label htmlFor={`${ids}-source`} className="ui-filter-label">
                  <span>Source</span>
                </label>
                <Dropdown
                  id={`${ids}-source`}
                  value={place.source_id}
                  onChange={(value) => setPlace({ ...place, source_id: value })}
                  options={sourceOptions}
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
                    onChange={(value) =>
                      setPlace({ ...place, statement: value })
                    }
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
                  Supports or contradicts counts in the public “Reported in N
                  studies” note; context does not.
                </p>
              </div>
            ) : null}
            {radio(
              'finding',
              'A place you already linked',
              findings.length === 0,
            )}
            {mode === 'finding' ? (
              <Dropdown
                ariaLabel="Place"
                value={findingId}
                onChange={setFindingId}
                options={findings.map((finding) => ({
                  value: finding.id,
                  label: finding.name,
                }))}
              />
            ) : null}
          </fieldset>
        )}

        <div className="mt-lg flex flex-wrap justify-end gap-sm">
          <Button variant="secondary" onClick={onClose}>
            {linked.length > 0 ? 'Done' : 'Cancel'}
          </Button>
          <Button disabled={!canLink} onClick={link}>
            Link
          </Button>
        </div>
      </div>
    </div>
  );
}

export default LinkPopup;
