import { type ReactNode, useContext, useId, useState } from 'react';

import {
  SavedVersionContext,
  useFieldLinks,
} from '../../context/FieldLinksContext';
import TextArea from '../TextArea';

// The 🔗 button of one field: how many sources it rests on, and the popup
// that shows and changes them. Without a link context (nothing to link to) it is not shown.
export function LinkButton({ path, label }: { path: string; label: string }) {
  const links = useFieldLinks();
  if (!links) {
    return null;
  }
  const own = links.linksOf(path);
  // The field's own links and what its part (section, marker, result) rests
  // on count alike: both are where its text comes from.
  const all = [
    ...own,
    ...links.restsOn(path).filter((id) => !own.includes(id)),
  ];
  const count = new Set(all.map(links.sourceOf)).size;
  const names = [...new Set(all.map(links.nameOf))].join('\n');
  return (
    <button
      type="button"
      className={`max-w-full shrink-0 truncate rounded-full border border-border px-2xs py-[0.1rem] text-xs ui-transition hover:border-brand-line ${
        count > 0 ? 'text-content-subtle' : 'text-content-faint'
      }`}
      aria-label={`Sources of ${label}: ${count === 0 ? 'none' : count}`}
      title={names || 'Not linked to a source'}
      onClick={() => links.open(path, label)}
    >
      🔗 {count === 0 ? '–' : count === 1 ? '1 source' : `${count} sources`}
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

// The saved value of a field, and a ↺ button that puts it back while the
// field holds something else.
function useSavedValue(value: string) {
  const version = useContext(SavedVersionContext);
  const [saved, setSaved] = useState({ version, value });
  if (saved.version !== version) {
    // Saved just now: what is in the field is the saved value.
    setSaved({ version, value });
  }
  return saved.value;
}

export function ResetButton({
  label,
  saved,
  value,
  onReset,
}: {
  label: string;
  saved: string;
  value: string;
  onReset: (value: string) => void;
}) {
  if (saved === value) {
    return null;
  }
  return (
    <button
      type="button"
      className="ui-icon-button shrink-0 px-2xs py-[0.1rem] text-xs"
      title="Put back the saved text"
      aria-label={`Put back the saved ${label}`}
      onClick={() => onReset(saved)}
    >
      ↺
    </button>
  );
}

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
  const saved = useSavedValue(value);
  return (
    <div className={`ui-filter-label min-w-0 ${className}`} data-path={path}>
      <div className="flex min-w-0 items-center justify-between gap-2xs">
        <label htmlFor={id}>{label}</label>
        <span className="flex min-w-0 items-center gap-3xs">
          <ResetButton
            label={label}
            saved={saved}
            value={value}
            onReset={onChange}
          />
          {path ? <LinkButton path={path} label={label} /> : null}
        </span>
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
