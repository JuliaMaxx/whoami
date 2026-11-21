import { useState } from 'react';

import Dropdown from '../Dropdown';

type Props = {
  label: string;
  ids: string[];
  // Every finding of the entry, with a short name.
  findings: { id: string; name: string }[];
  onChange: (ids: string[]) => void;
  // A marker needs at least one.
  required?: boolean;
};

// More findings than this read as a count until the curator asks for them.
const SHOWN_AT_ONCE = 3;

// The findings a whole section, marker or result rests on, as chips: the
// group-level links (pipeline grounding), shown next to the fields' own 🔗.
// A pipeline section often rests on a dozen: then one line says how many.
function GroupFindings({
  label,
  ids,
  findings,
  onChange,
  required = false,
}: Props) {
  const [shown, setShown] = useState(false);
  const many = ids.length > SHOWN_AT_ONCE;
  const free = findings.filter((finding) => !ids.includes(finding.id));
  return (
    <div className="flex flex-wrap items-center gap-2xs" aria-label={label}>
      <span className="ui-detail-note">
        Rests on{required ? ' (at least one)' : ''}:
      </span>
      {ids.length === 0 ? (
        <span
          className={`text-xs ${required ? 'text-warning-content' : 'text-content-faint'}`}
        >
          no finding
        </span>
      ) : null}
      {many ? (
        <>
          <span className="text-xs text-content-subtle">
            {ids.length} findings
          </span>
          <button
            type="button"
            className="ui-link text-xs"
            aria-expanded={shown}
            onClick={() => setShown((current) => !current)}
          >
            {shown ? 'Hide' : 'Show'}
          </button>
        </>
      ) : null}
      {!many || shown ? (
        <>
          {ids.map((id) => (
            <span
              key={id}
              className="ui-pill flex items-center gap-2xs px-sm py-4xs text-xs"
              title={findings.find((finding) => finding.id === id)?.name}
            >
              {id}
              <button
                type="button"
                className="text-content-faint hover:text-content"
                aria-label={`Remove ${id} from ${label}`}
                onClick={() => onChange(ids.filter((item) => item !== id))}
              >
                ×
              </button>
            </span>
          ))}
          {free.length > 0 ? (
            <Dropdown
              className="w-auto min-w-[9rem]"
              ariaLabel={`Add a finding to ${label}`}
              placeholder="+ finding"
              value=""
              onChange={(id) => onChange([...ids, id])}
              options={free.map((finding) => ({
                value: finding.id,
                label: finding.name,
              }))}
            />
          ) : null}
        </>
      ) : null}
    </div>
  );
}

export default GroupFindings;
