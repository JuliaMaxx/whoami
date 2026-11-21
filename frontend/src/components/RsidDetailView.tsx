import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import DisclosurePanel from './DisclosurePanel';
import SourceLink from './SourceLink';
import StatPill from './StatPill';
import type { RsidDetail } from '../types/api';
import { formatEvidenceLabel, formatRoleLabel } from '../utils/formatLabels';

type Props = {
  detail: RsidDetail;
  // The curator preview sits under the page's own h1, so it asks for an h2.
  titleAs?: 'h1' | 'h2';
  // Trait cards link to the served trait page. The curator preview turns this
  // off: a draft's trait is not served yet.
  linkTraits?: boolean;
};

// The public rendering of one rsID. RsidDetailPage shows it for a served
// marker and the curator preview shows it for a draft's markers, so what the
// curator approves is literally what visitors will see.
function RsidDetailView({
  detail,
  titleAs: Title = 'h1',
  linkTraits = true,
}: Props) {
  return (
    <>
      <section className="ui-panel-gradient" data-tooltip-boundary>
        <div className="ui-detail-hero-layout">
          <div>
            <p className="ui-eyebrow">{detail.gene ?? 'genetic marker'}</p>
            <Title className="ui-detail-title">{detail.rsid}</Title>
            <p className="ui-detail-lede">{detail.technical_summary}</p>
            <p className="ui-detail-note">
              Educational marker entry. Not medical advice; every genotype
              meaning is an association reported in the included research, not a
              certainty.
            </p>
          </div>
          <div className="ui-pill-collection">
            <StatPill
              label="Gene / region"
              value={detail.gene ?? 'Not specified'}
              tooltip="Gene or region linked to this rsID in the catalog."
              tone="accent"
            />
            <StatPill
              label="Linked traits"
              value={String(detail.traits.length)}
              tooltip="Number of trait entries that reference this rsID."
            />
            <StatPill
              label="Genotypes"
              value={String(detail.genotype_meanings.length)}
              tooltip="Count of reviewed genotype meanings for this rsID across the linked traits."
            />
            <StatPill
              label="Sources"
              value={String(detail.sources.length)}
              tooltip="Number of source cards linked to this rsID."
            />
          </div>
        </div>
      </section>

      <section className="mt-lg ui-panel">
        <p className="ui-eyebrow">technical data</p>
        <h2 className="ui-section-title">
          Genotype meanings in the current catalog
        </h2>
        <div className="ui-section-content-grid">
          {detail.genotype_meanings.map((meaning) => (
            <div
              key={`${meaning.genotype}-${meaning.meaning}`}
              className="ui-panel"
            >
              <div className="flex flex-wrap items-start justify-between gap-sm">
                <div>
                  <p className="ui-eyebrow">genotype</p>
                  <p className="ui-paragraph-strong mt-2xs">
                    {meaning.genotype}
                  </p>
                </div>
                <span className="ui-pill">{meaning.effect}</span>
              </div>
              <p className="mt-2xs ui-paragraph-muted">{meaning.meaning}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="ui-panel">
        <p className="ui-eyebrow">plain English</p>
        <h2 className="ui-section-title">What this marker means</h2>
        <div className="mt-lg">
          <div className="ui-panel-accent">
            <p className="ui-item-title">Short version</p>
            <p className="ui-item-body text-content">
              {detail.plain_english_summary}
            </p>
          </div>
          <div className="ui-section-content-grid">
            <div className="ui-panel-subtle">
              <p className="ui-item-title">Marker description</p>
              <p className="ui-item-body">{detail.description}</p>
            </div>
            {detail.story_sections.slice(0, 1).map((section) => (
              <div key={section.title} className="ui-panel-subtle">
                <p className="ui-item-title">{section.title}</p>
                <p className="ui-item-body">{section.body}</p>
              </div>
            ))}
          </div>
          {detail.interpretation_notes.length > 0 ? (
            <div className="ui-section-content-grid">
              {detail.interpretation_notes.slice(0, 2).map((section) => (
                <div key={section.title} className="ui-panel-subtle">
                  <p className="ui-item-title">{section.title}</p>
                  <p className="ui-item-body">{section.body}</p>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </section>

      <DisclosurePanel eyebrow="cross-links" title="Traits using this SNP">
        <div className="ui-section-content-grid">
          {detail.traits.map((trait) => {
            const card: ReactNode = (
              <>
                <p className="ui-eyebrow">{trait.category}</p>
                <h3 className="ui-card-link-heading">{trait.trait_name}</h3>
                <p className="ui-item-body">{trait.description}</p>
                <div className="ui-pill-collection">
                  <StatPill
                    label="Evidence"
                    value={formatEvidenceLabel(trait.evidence_level)}
                    tooltip="Evidence level of the linked trait entry."
                    tone="accent"
                  />
                  <StatPill
                    label="Role"
                    value={formatRoleLabel(trait.role)}
                    tooltip="Primary markers decide the outcome; context markers are only reported as agreeing or disagreeing."
                  />
                  {trait.genotype_meanings.map((meaning) => (
                    <StatPill
                      key={meaning.genotype}
                      label={meaning.genotype}
                      value={meaning.effect}
                      tone="accent"
                      tooltip={meaning.meaning}
                    />
                  ))}
                </div>
              </>
            );
            return linkTraits ? (
              <Link
                key={trait.trait_id}
                to={`/traits/${trait.trait_id}`}
                className="group ui-card-link"
                data-tooltip-boundary
              >
                {card}
              </Link>
            ) : (
              <div
                key={trait.trait_id}
                className="ui-card-static"
                data-tooltip-boundary
              >
                {card}
              </div>
            );
          })}
        </div>
      </DisclosurePanel>

      {detail.sources.length > 0 ? (
        <DisclosurePanel eyebrow="references" title="Sources">
          <div className="ui-section-content-grid">
            {detail.sources.map((source) => (
              <SourceLink
                key={`${source.name}-${source.url}`}
                source={source}
              />
            ))}
          </div>
        </DisclosurePanel>
      ) : null}
    </>
  );
}

export default RsidDetailView;
