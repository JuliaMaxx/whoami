import { useState } from 'react';

import DisclosurePanel from './DisclosurePanel';
import SourceLink from './SourceLink';
import StatPill from './StatPill';
import TeaserCard from './TeaserCard';
import type { TraitCatalogDetail } from '../types/api';
import { formatEvidenceLabel, formatRoleLabel } from '../utils/formatLabels';

type ExplanationMode = 'simple' | 'genetic' | 'technical';

const explanationModes: {
  value: ExplanationMode;
  label: string;
  view: string;
}[] = [
  { value: 'simple', label: 'Simple', view: 'friendly view' },
  { value: 'genetic', label: 'Genetic', view: 'genetic view' },
  { value: 'technical', label: 'Technical', view: 'technical view' },
];

type Props = {
  traitDetail: TraitCatalogDetail;
  // The curator preview sits under the page's own h1, so it asks for an h2.
  titleAs?: 'h1' | 'h2';
  // Marker cards link to the served rsID page. The curator preview turns this
  // off: a draft's marker may be missing there or belong to another trait.
  linkMarkers?: boolean;
};

// The public rendering of one catalog trait. TraitDetailPage shows it for a
// served trait and the curator page shows it for an entry's preview, so what
// the curator approves is literally what visitors will see.
function TraitDetailView({
  traitDetail,
  titleAs: Title = 'h1',
  linkMarkers = true,
}: Props) {
  const [explanationMode, setExplanationMode] =
    useState<ExplanationMode>('simple');

  const explanations = {
    simple: traitDetail.simple_explanation,
    genetic: traitDetail.genetic_explanation,
    technical: traitDetail.technical_explanation,
  };
  const activeMode = explanationModes.find(
    (mode) => mode.value === explanationMode,
  );

  return (
    <>
      <section className="ui-panel-gradient" data-tooltip-boundary>
        <div className="ui-detail-hero-layout">
          <div>
            <p className="ui-eyebrow">{traitDetail.category}</p>
            <Title className="ui-detail-title">{traitDetail.name}</Title>
            <p className="ui-detail-lede-lg">{traitDetail.description}</p>
            <p className="ui-detail-note">
              Educational catalog entry. Not medical advice; every outcome is an
              association reported in the included research, not a certainty.
            </p>
          </div>
          <div>
            {traitDetail.keywords.length > 0 ? (
              <div className="mt-lg">
                <p className="ui-eyebrow">keywords</p>
                <div className="mt-2xs flex flex-wrap gap-2xs">
                  {traitDetail.keywords.map((keyword, index) => (
                    <span key={`${keyword}-${index}`} className="ui-pill">
                      {keyword}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
        </div>
        <div className="ui-pill-collection">
          <StatPill
            label="Evidence"
            value={formatEvidenceLabel(traitDetail.evidence_level)}
            tooltip={traitDetail.evidence_note}
            tone="accent"
          />
          <StatPill
            label="Markers"
            value={String(traitDetail.markers.length)}
            tooltip="Number of reviewed markers used by this trait."
          />
          <StatPill
            label="Sources"
            value={String(traitDetail.sources.length)}
            tooltip="Number of source cards attached to this trait."
          />
        </div>
      </section>

      <section className="mt-lg grid gap-md lg:grid-cols-2">
        <div className="ui-panel">
          <div className="flex flex-wrap items-center justify-between gap-md">
            <div>
              <p className="ui-eyebrow">trait field guide</p>
              <h2 className="ui-section-title">Different perspectives</h2>
            </div>
            <div className="ui-segmented-control">
              {explanationModes.map((mode) => (
                <button
                  key={mode.value}
                  type="button"
                  onClick={() => setExplanationMode(mode.value)}
                  className={`ui-segmented-control-option ${
                    explanationMode === mode.value
                      ? 'ui-segmented-control-option-active'
                      : 'ui-segmented-control-option-inactive'
                  }`}
                >
                  {mode.label}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-lg ui-panel-accent">
            <p className="ui-eyebrow-accent">{activeMode?.view}</p>
            <div className="mt-lg grid gap-md">
              {explanations[explanationMode].map((entry, index) => (
                <div
                  key={`${index}-${entry.title}`}
                  className="ui-panel-subtle"
                >
                  <p className="ui-item-title">{entry.title}</p>
                  <p className="ui-item-body">{entry.body}</p>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="ui-panel">
          <p className="ui-eyebrow">everyday context</p>
          <h2 className="ui-section-title">Useful ways to think about it</h2>
          <div className="mt-lg grid gap-md">
            {traitDetail.practical_takeaway.map((entry, index) => (
              <div key={`${index}-${entry.title}`} className="ui-panel-subtle">
                <p className="ui-item-title">{entry.title}</p>
                <p className="ui-item-body">{entry.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="ui-panel-gradient border-brand-line">
        <div>
          <p className="ui-eyebrow">research spotlight</p>
          <h2 className="ui-section-title">Find out more about this trait</h2>
        </div>
        <div className="ui-section-content-grid">
          {traitDetail.research_spotlight.map((entry, index) => (
            <article
              key={`${index}-${entry.title}`}
              className={index < 2 ? 'ui-panel-accent' : 'ui-panel-subtle'}
            >
              <p className="ui-item-title">{entry.title}</p>
              <p className="ui-item-body">{entry.body}</p>
            </article>
          ))}
        </div>
      </section>

      <DisclosurePanel eyebrow="model ingredients" title="Genetic contributors">
        <div className="ui-section-content-grid">
          {traitDetail.markers.map((marker) => (
            <TeaserCard
              key={marker.rsid}
              to={linkMarkers ? `/rsids/${marker.rsid}` : undefined}
              eyebrow={marker.rsid}
              title={marker.gene}
              description={marker.description}
              footer={
                <>
                  {marker.genotype_meanings.length > 0 ? (
                    <StatPill
                      label="Known genotypes"
                      value={marker.genotype_meanings
                        .map((meaning) => meaning.genotype)
                        .join(', ')}
                      tooltip="Genotypes this trait entry has reviewed wording for."
                      tone="accent"
                    />
                  ) : null}
                  <StatPill
                    label="Role"
                    value={formatRoleLabel(marker.role)}
                    tooltip="Primary markers decide the outcome; context markers are only reported as agreeing or disagreeing."
                  />
                </>
              }
            />
          ))}
        </div>
      </DisclosurePanel>

      <DisclosurePanel
        eyebrow="what it leaves out"
        title="Limits of this trait"
      >
        <p className="ui-item-body">{traitDetail.model_limit_summary}</p>
        <ul className="mt-md grid gap-2xs">
          {traitDetail.limitations.map((limitation, index) => (
            <li
              key={`${index}-${limitation}`}
              className="ui-panel-subtle ui-item-body-faint"
            >
              {limitation}
            </li>
          ))}
        </ul>
      </DisclosurePanel>

      {traitDetail.sources.length > 0 ? (
        <DisclosurePanel eyebrow="references" title="Sources">
          <div className="ui-section-content-grid">
            {traitDetail.sources.map((source, index) => (
              <SourceLink key={`${index}-${source.name}`} source={source} />
            ))}
          </div>
        </DisclosurePanel>
      ) : null}
    </>
  );
}

export default TraitDetailView;
