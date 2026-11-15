import type { CheckItem, EntryEvidence, Finding } from '../../types/api';
import SourceLink from '../SourceLink';

type Props = {
  checks: CheckItem[];
  evidence: EntryEvidence;
};

const supportTones: Record<Finding['support'], string> = {
  supports: 'ui-badge-success',
  contradicts: 'ui-badge-danger',
  context: 'border-border bg-surface-overlay text-content-subtle',
};

function EntryEvidencePanel({ checks, evidence }: Props) {
  const errors = checks.filter((check) => check.level === 'error');
  const warnings = checks.filter((check) => check.level === 'warning');
  const orderedChecks = [...errors, ...warnings];
  const sourceById = new Map(
    evidence.sources.map((source) => [source.id, source]),
  );

  return (
    <div className="grid gap-xl">
      <section className="ui-panel">
        <p className="ui-eyebrow">automatic checks</p>
        <h2 className="ui-section-title">
          {checks.length === 0
            ? 'No findings from the checks'
            : `${errors.length} errors, ${warnings.length} warnings`}
        </h2>
        {orderedChecks.length > 0 ? (
          <ul className="mt-lg grid gap-2xs">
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
                  <p className="ui-item-body">{check.message}</p>
                </div>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <section className="ui-panel">
        <p className="ui-eyebrow">findings</p>
        <h2 className="ui-section-title">What the sources report</h2>
        {evidence.findings.length === 0 ? (
          <p className="ui-item-body">This entry cites no findings.</p>
        ) : (
          <div className="ui-section-content-stack">
            {evidence.findings.map((finding) => {
              const source = sourceById.get(finding.source_id);

              return (
                <article key={finding.id} className="ui-panel-subtle">
                  <div className="flex flex-wrap items-center gap-2xs">
                    <span className="ui-eyebrow">{finding.id}</span>
                    <span
                      className={`ui-result-badge ${supportTones[finding.support]}`}
                    >
                      {finding.support}
                    </span>
                    {source ? (
                      <a
                        href={source.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="ui-link text-sm"
                      >
                        {source.name}
                      </a>
                    ) : (
                      <span className="ui-paragraph-subtle">
                        {finding.source_id}
                      </span>
                    )}
                  </div>
                  <p className="ui-item-body text-content">
                    {finding.statement}
                  </p>
                  <p className="ui-detail-note mt-2xs">{finding.locator}</p>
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
            })}
          </div>
        )}
      </section>

      <section className="ui-panel">
        <p className="ui-eyebrow">sources</p>
        <h2 className="ui-section-title">References</h2>
        {evidence.sources.length === 0 ? (
          <p className="ui-item-body">This entry lists no sources.</p>
        ) : (
          <div className="ui-section-content-grid">
            {evidence.sources.map((source) => (
              <div key={source.id} className="grid gap-2xs">
                <SourceLink source={source} />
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
    </div>
  );
}

export default EntryEvidencePanel;
