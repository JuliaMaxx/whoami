import { useFieldLinks } from '../../context/FieldLinksContext';

type Props = {
  // What the part is, in words: "the Simple layer section 2", "the marker
  // rs762551", "the result “Fast”".
  label: string;
  ids: string[];
  // Kept for the callers; the names come from the link context.
  findings?: { id: string; name: string; url?: string | null }[];
  onChange: (ids: string[]) => void;
  // A marker needs at least one.
  required?: boolean;
};

// The 🔗 of a whole section, result or marker: the places in sources the
// part rests on, which count for every text of it. One snippet linked here
// supports all of them; the same popup as a field's changes the list.
function GroupFindings({ label, ids, onChange, required = false }: Props) {
  const links = useFieldLinks();
  if (!links) {
    return null;
  }
  const count = new Set(ids.map(links.sourceOf)).size;
  const names = [...new Set(ids.map(links.nameOf))].join('\n');
  const missing = required && ids.length === 0;
  return (
    <div className="flex flex-wrap items-center gap-2xs">
      <button
        type="button"
        className={`max-w-full truncate rounded-full border px-sm py-[0.15rem] text-xs ui-transition hover:border-brand-line ${
          missing
            ? 'border-warning-line text-warning-content'
            : count > 0
              ? 'border-border text-content-subtle'
              : 'border-border text-content-faint'
        }`}
        title={names || 'Not linked to a source yet'}
        aria-label={`Sources of ${label}: ${count === 0 ? 'none' : count}`}
        onClick={() =>
          links.openGroup({
            kind: 'group',
            label,
            ids,
            required,
            onSave: onChange,
          })
        }
      >
        🔗 Sources of the whole part ·{' '}
        {count === 0 ? 'none' : count === 1 ? '1 source' : `${count} sources`}
      </button>
      {missing ? (
        <span className="text-xs text-warning-content">
          needs at least one place in a source
        </span>
      ) : null}
    </div>
  );
}

export default GroupFindings;
