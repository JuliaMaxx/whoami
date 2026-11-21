import { type ReactNode, useId } from 'react';

import { useFieldLinks } from '../../context/FieldLinksContext';
import TextArea from '../TextArea';

// The 🔗 button of one field: the ids linked to it, and the popup to change
// them. Without a link context (nothing to link to) it is not shown.
export function LinkButton({ path, label }: { path: string; label: string }) {
  const links = useFieldLinks();
  if (!links) {
    return null;
  }
  const ids = links.linksOf(path);
  const names = ids.map(links.nameOf).join(' · ');
  // Not linked itself, but covered by what its part rests on.
  const rests = ids.length === 0 ? links.restsOn(path) : [];
  const via = rests.join(', ');
  // A long list of ids reads as a count; the list stays in the tooltip.
  const viaShort = rests.length > 2 ? `${rests.length} findings` : via;
  return (
    <button
      type="button"
      className={`max-w-full shrink-0 truncate rounded-full border px-2xs py-[0.1rem] text-xs ui-transition hover:border-brand-line ${
        ids.length > 0
          ? 'border-brand-line text-content-accent'
          : via
            ? 'border-border text-content-subtle'
            : 'border-border text-content-faint'
      }`}
      aria-label={`Links for ${label}: ${names || (via ? `rests on ${via}` : 'none')}`}
      title={
        names ||
        (via
          ? `Covered by what this part rests on: ${via}`
          : 'Not linked to a source')
      }
      onClick={() => links.open(path, label)}
    >
      🔗 {names || (via ? `via ${viaShort}` : '–')}
    </button>
  );
}

type FieldProps = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  // 1: a one-line input; more: a box that grows with its text.
  rows?: number;
  // The field path for links and for jumping to a missing item.
  path?: string;
  placeholder?: string;
  hint?: ReactNode;
  className?: string;
  maxLength?: number;
};

// A labelled text field with its 🔗 button.
export function Field({
  label,
  value,
  onChange,
  rows = 3,
  path,
  placeholder,
  hint,
  className = '',
  maxLength,
}: FieldProps) {
  const id = useId();
  return (
    <div className={`ui-filter-label min-w-0 ${className}`} data-path={path}>
      <div className="flex min-w-0 items-center justify-between gap-2xs">
        <label htmlFor={id}>{label}</label>
        {path ? <LinkButton path={path} label={label} /> : null}
      </div>
      {rows === 1 ? (
        <input
          id={id}
          className="ui-search-input font-normal"
          value={value}
          placeholder={placeholder}
          maxLength={maxLength}
          onChange={(event) => onChange(event.target.value)}
        />
      ) : (
        <TextArea
          id={id}
          rows={rows}
          value={value}
          placeholder={placeholder}
          onChange={onChange}
        />
      )}
      {hint ? <p className="ui-detail-note font-normal">{hint}</p> : null}
    </div>
  );
}

type GroupProps = {
  id: string;
  title: string;
  // Shown after the title: "(3)".
  count?: number;
  // One line under the title while folded.
  summary?: string;
  open: boolean;
  onToggle: () => void;
  actions?: ReactNode;
  children: ReactNode;
};

// A foldable group of the editor, with its count in the header.
export function FoldGroup({
  id,
  title,
  count,
  summary,
  open,
  onToggle,
  actions,
  children,
}: GroupProps) {
  const bodyId = useId();
  return (
    <section className="ui-panel p-md sm:p-lg" data-group={id}>
      <div className="flex flex-wrap items-center justify-between gap-sm">
        <button
          type="button"
          className="flex min-w-0 flex-1 items-center gap-sm text-left"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={onToggle}
        >
          <span
            aria-hidden="true"
            className={`ui-transition text-content-faint ${open ? 'rotate-90' : ''}`}
          >
            ▸
          </span>
          <span className="min-w-0">
            <span className="block text-lg font-semibold text-content">
              {title}
              {count !== undefined ? (
                <span className="text-content-faint"> ({count})</span>
              ) : null}
            </span>
            {!open && summary ? (
              <span className="ui-detail-note block truncate">{summary}</span>
            ) : null}
          </span>
        </button>
        {open && actions ? (
          <div className="flex flex-wrap gap-2xs">{actions}</div>
        ) : null}
      </div>
      <div id={bodyId} hidden={!open} className="mt-md grid min-w-0 gap-md">
        {children}
      </div>
    </section>
  );
}

// Small buttons that move or remove an item of a list.
export function ItemTools({
  index,
  count,
  name,
  onMove,
  onRemove,
  canRemove = true,
  confirm,
}: {
  index: number;
  count: number;
  name: string;
  onMove: (from: number, to: number) => void;
  onRemove: (index: number) => void;
  canRemove?: boolean;
  // Asked before removing an item that holds text; an empty one goes at once.
  confirm?: string;
}) {
  const tool =
    'ui-icon-button px-2xs py-[0.15rem] text-xs disabled:cursor-not-allowed disabled:opacity-40';
  return (
    <span className="flex shrink-0 gap-4xs">
      <button
        type="button"
        className={tool}
        disabled={index === 0}
        aria-label={`Move ${name} up`}
        onClick={() => onMove(index, index - 1)}
      >
        ↑
      </button>
      <button
        type="button"
        className={tool}
        disabled={index === count - 1}
        aria-label={`Move ${name} down`}
        onClick={() => onMove(index, index + 1)}
      >
        ↓
      </button>
      <button
        type="button"
        className={tool}
        disabled={!canRemove}
        title={canRemove ? undefined : 'A group keeps at least one'}
        aria-label={`Remove ${name}`}
        onClick={() => {
          if (!confirm || window.confirm(confirm)) {
            onRemove(index);
          }
        }}
      >
        ×
      </button>
    </span>
  );
}
