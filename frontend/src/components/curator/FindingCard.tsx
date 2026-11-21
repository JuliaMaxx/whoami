import type { ReactNode } from 'react';

import type { DraftFinding, EntryEvidence, Finding } from '../../types/api';

type Source = EntryEvidence['sources'][number];

const supportTones: Record<Finding['support'], string> = {
  supports: 'ui-badge-success',
  contradicts: 'ui-badge-danger',
  context: 'border-border bg-surface-overlay text-content-subtle',
};

// One place in a source: what it says, where, the exact words and what it
// is about. In the Evidence tab and in the overlay a link opens.
function FindingCard({
  finding,
  source,
  id,
  actions,
}: {
  finding: Finding | DraftFinding;
  source: Source | undefined;
  // The element id to scroll to (the Evidence tab), if any.
  id?: string;
  // Buttons on the card's first line (edit, delete).
  actions?: ReactNode;
}) {
  return (
    <article id={id} className="ui-panel-subtle scroll-mt-24 ui-transition">
      <div className="flex flex-wrap items-center gap-2xs">
        <span className="ui-eyebrow">{finding.id}</span>
        <span className={`ui-result-badge ${supportTones[finding.support]}`}>
          {finding.support}
        </span>
        {source && !source.url ? (
          <span className="text-sm text-content">{source.name}</span>
        ) : source ? (
          <a
            href={source.url}
            target="_blank"
            rel="noopener noreferrer"
            className="ui-link text-sm"
          >
            {source.name} ↗
          </a>
        ) : (
          <span className="ui-paragraph-subtle">{finding.source_id}</span>
        )}
        {actions ? (
          <span className="ml-auto flex flex-wrap gap-2xs">{actions}</span>
        ) : null}
      </div>
      <p className="ui-item-body text-content">{finding.statement}</p>
      <p className="ui-detail-note mt-2xs wrap-anywhere">{finding.locator}</p>
      {finding.quote ? (
        <blockquote className="mt-2xs border-l border-brand-line pl-sm text-sm italic leading-regular text-content-subtle">
          {finding.quote}
        </blockquote>
      ) : null}
      {finding.rsid ||
      finding.allele ||
      finding.phenotype ||
      finding.population ? (
        <div className="mt-sm flex flex-wrap gap-2xs">
          {finding.rsid ? (
            <span className="ui-pill">{finding.rsid}</span>
          ) : null}
          {finding.allele ? (
            <span className="ui-pill">allele {finding.allele}</span>
          ) : null}
          {finding.phenotype ? (
            <span className="ui-pill">{finding.phenotype}</span>
          ) : null}
          {finding.population ? (
            <span className="ui-pill">{finding.population}</span>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

export default FindingCard;
