import { useContext, useState } from 'react';

import { EvidenceJumpContext } from '../../context/FieldLinksContext';
import Dropdown from '../Dropdown';

type Props = {
  label: string;
  ids: string[];
  // Every finding of the entry: "source name · where", and the source's link.
  findings: { id: string; name: string; url?: string | null }[];
  onChange: (ids: string[]) => void;
  // A marker needs at least one.
  required?: boolean;
};

// More findings than this read as a count until the curator asks for them.
const SHOWN_AT_ONCE = 3;

// The places in sources a whole section, marker or result rests on, as chips
// named by their source: the group-level links (pipeline grounding), which
// count for every field of the part. A pipeline section often rests on a
// dozen: the first few show, "+N more" shows the rest.
function GroupFindings({
  label,
  ids,
  findings,
  onChange,
  required = false,
}: Props) {
  const [shown, setShown] = useState(false);
  const showEvidence = useContext(EvidenceJumpContext);
  const many = ids.length > SHOWN_AT_ONCE;
  const visible = many && !shown ? ids.slice(0, SHOWN_AT_ONCE) : ids;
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
          nothing yet
        </span>
      ) : null}
      {visible.map((id) => {
        const finding = findings.find((item) => item.id === id);
        const name = finding?.name ?? id;
        return (
          <span
            key={id}
            className="ui-pill flex max-w-full min-w-0 items-center gap-2xs px-sm py-4xs text-xs"
          >
            {showEvidence ? (
              <button
                type="button"
                className="min-w-0 truncate text-left hover:text-content"
                title={`${name} (show it in the Evidence tab)`}
                onClick={() => showEvidence(id)}
              >
                {name}
              </button>
            ) : (
              <span className="min-w-0 truncate" title={name}>
                {name}
              </span>
            )}
            {finding?.url ? (
              <a
                href={finding.url}
                target="_blank"
                rel="noopener noreferrer"
                className="shrink-0 text-content-faint hover:text-content"
                aria-label={`Open ${name}`}
                title="Open the source"
              >
                ↗
              </a>
            ) : null}
            <button
              type="button"
              className="shrink-0 text-content-faint hover:text-content"
              aria-label={`Remove ${name} from ${label}`}
              onClick={() => onChange(ids.filter((item) => item !== id))}
            >
              ×
            </button>
          </span>
        );
      })}
      {many ? (
        <button
          type="button"
          className="ui-link text-xs"
          aria-expanded={shown}
          onClick={() => setShown((current) => !current)}
        >
          {shown ? 'Show fewer' : `+${ids.length - SHOWN_AT_ONCE} more`}
        </button>
      ) : null}
      {free.length > 0 ? (
        <Dropdown
          className="w-auto max-w-full min-w-[9rem]"
          menuWidth={32}
          ariaLabel={`Add a place to ${label}`}
          placeholder="+ add"
          value=""
          onChange={(id) => onChange([...ids, id])}
          options={free.map((finding) => ({
            value: finding.id,
            label: finding.name,
          }))}
        />
      ) : null}
    </div>
  );
}

export default GroupFindings;
