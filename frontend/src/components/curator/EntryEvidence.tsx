import type {
  CheckItem,
  DraftFinding,
  EntryEvidence,
  Finding,
} from '../../types/api';
import { useContext, useState } from 'react';

import { useConfirm } from '../../context/ConfirmContext';
import { EvidenceJumpContext } from '../../context/FieldLinksContext';
import { isOwnPlace, type PlaceInput } from '../../utils/entryFields';
import { scrollToEvidence } from '../../utils/evidence';
import { countOf } from '../../utils/runs';
import SourceLink from '../SourceLink';
import FindingCard from './FindingCard';
import { PlaceDialog } from './PlaceForm';

// An entry's evidence, or a manual draft's (whose findings are still loose,
// e.g. an allele not checked yet): the panel only shows them.
export type ShownEvidence = {
  sources: EntryEvidence['sources'];
  findings: (Finding | DraftFinding)[];
};

type Props = {
  checks: CheckItem[];
  evidence: ShownEvidence;
  // One line under the sources' heading, e.g. where they were found.
  sourcesNote?: string;
  // Places the curator wrote ("F1"...) can be changed and deleted here.
  onEditPlace?: (id: string, place: PlaceInput) => void;
  onDeletePlace?: (id: string) => void;
};

function escapeRegExp(text: string) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// A check's message with every finding or source id in it as a link to
// that row.
function Message({ text, ids }: { text: string; ids: string[] }) {
  const jump = useContext(EvidenceJumpContext) ?? scrollToEvidence;
  if (ids.length === 0) {
    return <>{text}</>;
  }
  const pattern = new RegExp(
    `(?<![\\w])(${[...ids]
      .sort((a, b) => b.length - a.length)
      .map(escapeRegExp)
      .join('|')})(?![\\w])`,
    'g',
  );
  const parts = text.split(pattern);
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <button
            key={index}
            type="button"
            className="ui-link"
            title="Show it below"
            onClick={() => jump(part)}
          >
            {part}
          </button>
        ) : (
          part
        ),
      )}
    </>
  );
}

function EntryEvidencePanel({
  checks,
  evidence,
  sourcesNote,
  onEditPlace,
  onDeletePlace,
}: Props) {
  const ask = useConfirm();
  const [editing, setEditing] = useState<string | null>(null);
  const edited = evidence.findings.find((finding) => finding.id === editing);
  const errors = checks.filter((check) => check.level === 'error');
  const warnings = checks.filter((check) => check.level === 'warning');
  // "Not linked yet" comes once per field of a manual entry: it folds into
  // one line so the other warnings stay readable.
  const unlinked = warnings.filter(
    (check) => check.name.toLowerCase() === 'unlinked_field',
  );
  const orderedChecks = [
    ...errors,
    ...warnings.filter((check) => !unlinked.includes(check)),
  ];
  const sourceById = new Map(
    evidence.sources.map((source) => [source.id, source]),
  );
  const knownIds = [
    ...evidence.sources.map((source) => source.id),
    ...evidence.findings.map((finding) => finding.id),
  ].filter(Boolean);

  return (
    <div className="grid gap-xl">
      <section className="ui-panel">
        <p className="ui-eyebrow">automatic checks</p>
        <h2 className="ui-section-title">
          {orderedChecks.length === 0
            ? 'All checks passed'
            : `${countOf(errors.length, 'error')}, ${countOf(orderedChecks.length - errors.length, 'warning')}`}
        </h2>
        {orderedChecks.length > 0 ? (
          <ul className="mt-lg grid gap-2xs md:ui-scroll-area md:max-h-96">
            {orderedChecks.map((check, index) => (
              <li
                key={`${index}-${check.name}`}
                className="ui-panel-subtle flex flex-wrap items-start gap-sm"
              >
                <span
                  className={`ui-result-badge ${
                    check.level === 'error'
                      ? 'ui-badge-danger'
                      : 'ui-badge-warning'
                  }`}
                >
                  {check.level}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="ui-eyebrow">{check.name}</p>
                  <p className="ui-item-body wrap-anywhere">
                    <Message text={check.message} ids={knownIds} />
                  </p>
                </div>
              </li>
            ))}
          </ul>
        ) : null}
        {unlinked.length > 0 ? (
          <details className="ui-fold mt-sm rounded-sm border border-border p-sm">
            <summary className="text-sm text-content-subtle">
              {unlinked.length} field{unlinked.length === 1 ? '' : 's'} not
              linked to a source yet
            </summary>
            <ul className="mt-2xs grid gap-4xs md:ui-scroll-area md:max-h-60">
              {unlinked.map((check, index) => (
                <li
                  key={`${index}-${check.message}`}
                  className="text-xs leading-regular text-content-subtle wrap-anywhere"
                >
                  {check.message}
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </section>

      <section className="ui-panel">
        <p className="ui-eyebrow">findings</p>
        <h2 className="ui-section-title">What the sources report</h2>
        {evidence.findings.length === 0 ? (
          <p className="ui-item-body">This entry cites no findings.</p>
        ) : (
          <div className="ui-section-content-stack md:ui-scroll-area md:max-h-[40rem]">
            {evidence.findings.map((finding) => {
              const source = sourceById.get(finding.source_id);

              const own = isOwnPlace(finding.id);
              return (
                <FindingCard
                  key={finding.id}
                  id={`ev-${finding.id}`}
                  finding={finding}
                  source={source}
                  actions={
                    own && (onEditPlace || onDeletePlace) ? (
                      <>
                        {onEditPlace ? (
                          <button
                            type="button"
                            className="ui-link text-xs"
                            onClick={() => setEditing(finding.id)}
                          >
                            ✎ Change
                          </button>
                        ) : null}
                        {onDeletePlace ? (
                          <button
                            type="button"
                            className="ui-link text-xs"
                            onClick={() =>
                              void ask({
                                title: 'Delete this place?',
                                message: `${finding.id} (${finding.locator}): it is removed with every link to it.`,
                                confirmLabel: 'Delete place',
                                danger: true,
                              }).then((yes) => yes && onDeletePlace(finding.id))
                            }
                          >
                            🗑 Delete
                          </button>
                        ) : null}
                      </>
                    ) : null
                  }
                />
              );
            })}
          </div>
        )}
      </section>

      <section className="ui-panel">
        <p className="ui-eyebrow">sources</p>
        <h2 className="ui-section-title">References</h2>
        {sourcesNote ? (
          <p className="ui-detail-note mt-2xs">{sourcesNote}</p>
        ) : null}
        {evidence.sources.length === 0 ? (
          <p className="ui-item-body">This entry lists no sources.</p>
        ) : (
          <div className="ui-section-content-grid">
            {evidence.sources.map((source) => (
              <div
                key={source.id}
                id={`ev-${source.id}`}
                className="grid scroll-mt-24 gap-2xs rounded-md ui-transition"
              >
                {source.url ? (
                  <SourceLink source={source} />
                ) : (
                  // A manual source still being written: no link yet.
                  <div className="ui-panel-subtle">
                    <p className="ui-item-title">{source.name}</p>
                    <p className="ui-item-body">{source.reference}</p>
                    <p className="ui-detail-note">{source.notes}</p>
                  </div>
                )}
                <p className="ui-detail-note break-words">
                  {source.id}
                  {source.doi ? ` · DOI ${source.doi}` : ''}
                  {source.pmid ? ` · PMID ${source.pmid}` : ''}
                </p>
              </div>
            ))}
          </div>
        )}
      </section>
      {edited && onEditPlace ? (
        <PlaceDialog
          title={`Change ${edited.id}`}
          sources={evidence.sources.map((source) => ({
            id: source.id,
            name: source.name,
          }))}
          initial={{
            source_id: edited.source_id,
            locator: edited.locator,
            statement: edited.statement,
            support: edited.support,
            quote: edited.quote ?? '',
          }}
          saveLabel="Save the place"
          onCancel={() => setEditing(null)}
          onSave={(place) => {
            onEditPlace(edited.id, place);
            setEditing(null);
          }}
        />
      ) : null}
    </div>
  );
}

export default EntryEvidencePanel;
