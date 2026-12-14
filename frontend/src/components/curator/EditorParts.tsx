import { Fragment, type ReactNode, useId, useState } from 'react';

import { useConfirm } from '../../context/ConfirmContext';
import { useFieldLinks } from '../../context/FieldLinksContext';
import { sameValue, useSaved } from '../../hooks/useEditorReset';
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

// ↺: puts back the saved version of a field, an item (a section, a result,
// a marker) or a whole group, shown only while it differs from it.
export function SavedReset<T>({
  label,
  value,
  onReset,
  text,
}: {
  label: string;
  value: T;
  onReset: (saved: T) => void;
  // Words after the ↺ ("Reset section"); a field shows the ↺ alone.
  text?: string;
}) {
  const saved = useSaved(value);
  if (sameValue(saved, value)) {
    return null;
  }
  return (
    <button
      type="button"
      className="ui-icon-button shrink-0 px-2xs py-[0.1rem] text-xs"
      title={`Put back the saved ${label}`}
      aria-label={`Put back the saved ${label}`}
      onClick={() => onReset(saved)}
    >
      ↺{text ? ` ${text}` : ''}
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
  return (
    <div className={`ui-filter-label min-w-0 ${className}`} data-path={path}>
      <div className="flex min-w-0 items-center justify-between gap-2xs">
        <label htmlFor={id}>{label}</label>
        <span className="flex min-w-0 items-center gap-3xs">
          <SavedReset label={label} value={value} onReset={onChange} />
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
  // The group's part of the entry (its order, its items, its links) and how
  // to put the saved one back: "↺ Reset section" in the header.
  reset?: { value: unknown; apply: (saved: never) => void };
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
  reset,
  children,
}: GroupProps) {
  const bodyId = useId();
  // A reset starts the group's fields afresh: their saved values are what
  // they hold again.
  const [round, setRound] = useState(0);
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
              <span className="ui-detail-note block wrap-anywhere">
                {summary}
              </span>
            ) : null}
          </span>
        </button>
        <div className="flex flex-wrap items-center gap-2xs">
          {reset ? (
            <SavedReset
              label={`${title} section`}
              value={reset.value}
              text="Reset section"
              onReset={(saved) => {
                (reset.apply as (value: unknown) => void)(saved);
                setRound((value) => value + 1);
              }}
            />
          ) : null}
          {open && actions ? actions : null}
        </div>
      </div>
      <div id={bodyId} hidden={!open} className="mt-md grid min-w-0 gap-md">
        <Fragment key={round}>{children}</Fragment>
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
  const ask = useConfirm();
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
          if (!confirm) {
            onRemove(index);
            return;
          }
          void ask({
            title: confirm,
            confirmLabel: 'Remove',
            danger: true,
          }).then((yes) => {
            if (yes) {
              onRemove(index);
            }
          });
        }}
      >
        ×
      </button>
    </span>
  );
}
