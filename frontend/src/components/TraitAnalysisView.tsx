import ResultToneBadge from './ResultToneBadge';
import StatPill from './StatPill';
import TraitDetailRsidCard from './TraitDetailRsidCard';
import DisclosurePanel from './DisclosurePanel';
import SourceLink from './SourceLink';
import type { TraitAnalysisMetrics, TraitCatalogDetail } from '../types/api';
import {
  formatEvidenceLabel,
  formatMarkersFound,
  formatStatusLabel,
} from '../utils/formatLabels';

type Props = {
  trait: TraitCatalogDetail;
  analysis: TraitAnalysisMetrics;
  // Marker cards link to the served rsID page; the curator preview turns
  // this off (a draft's marker may be missing there).
  linkMarkers?: boolean;
  // The curator preview sits under the page's own h1, so it asks for an h2.
  titleAs?: 'h1' | 'h2';
};

// The result page of one trait for one upload. TraitAnalysisPage shows it for
// the visitor's file; the curator preview shows it for every genotype.
function TraitAnalysisView({
  trait,
  analysis,
  linkMarkers = true,
  titleAs: Title = 'h1',
}: Props) {
  const primary = analysis.markers.find((marker) => marker.role === 'primary');

  return (
    <>
      <section className="ui-panel-gradient" data-tooltip-boundary>
        <div className="flex justify-start items-center gap-md">
          <p className="ui-eyebrow">{trait.category}</p>
          <ResultToneBadge
            tone={analysis.tone}
            label={analysis.result_content.label}
            tooltip={analysis.result_content.card_tooltip}
          />
        </div>
        <div className="ui-detail-hero-layout">
          <div>
            <Title className="ui-detail-title">
              {analysis.result_content.headline}
            </Title>
            <p className="ui-detail-lede-lg">
              {analysis.result_content.outcome_summary}
            </p>
            <p className="ui-detail-note">
              {analysis.result_content.headline_tooltip}
            </p>
            <p className="ui-detail-note">
              This view is based only on markers found in your uploaded file. It
              is an association from the included research, not a certainty, and
              it is educational, not medical advice.
            </p>
          </div>
          <div className="ui-pill-collection">
            <StatPill
              label="Evidence"
              value={formatEvidenceLabel(trait.evidence_level)}
              tone="accent"
              tooltip={analysis.evidence_note}
            />
            <StatPill
              label="Markers found"
              value={formatMarkersFound(
                analysis.markers_found,
                analysis.markers_total,
              )}
              tooltip="How many of this trait's markers had a usable call in your file."
            />
            <StatPill
              label="Outcome"
              value={analysis.result_content.label}
              tooltip="The reviewed outcome selected by the primary marker's genotype, or 'Unavailable' when it could not be read."
            />
          </div>
        </div>
      </section>

      {trait.practical_takeaway.length > 0 ? (
        <section className="ui-panel  border-brand-line">
          <p className="ui-eyebrow">practical takeaways</p>
          <h2 className="ui-section-title">What this result is useful for</h2>
          <div className="ui-section-content-grid">
            {trait.practical_takeaway.map((entry, index) => (
              <article
                key={`${index}-${entry.title}`}
                className="ui-panel-subtle"
              >
                <p className="ui-item-title">{entry.title}</p>
                <p className="ui-item-body">{entry.body}</p>
              </article>
            ))}
          </div>
        </section>
      ) : null}

      <DisclosurePanel
        eyebrow="your marker trace"
        title="How your file was read"
      >
        <p className="ui-paragraph-faint">
          Read as {analysis.upload.provider_label}, {analysis.upload.rows_read}{' '}
          rows. Alleles are assumed to be reported on the forward strand.
        </p>
        {analysis.upload.diagnostics.length > 0 ? (
          <ul className="mt-2xs grid gap-4xs">
            {analysis.upload.diagnostics.slice(0, 5).map((note, index) => (
              <li key={`${index}-${note}`} className="ui-item-body-faint">
                {note}
              </li>
            ))}
          </ul>
        ) : null}
        <div className="ui-section-content-stack">
          {analysis.markers.map((markerAnalysis) => {
            const marker = trait.markers.find(
              (candidate) => candidate.rsid === markerAnalysis.rsid,
            );
            return marker ? (
              <TraitDetailRsidCard
                key={markerAnalysis.rsid}
                analysis={markerAnalysis}
                marker={marker}
                linked={linkMarkers}
              />
            ) : null;
          })}
        </div>
      </DisclosurePanel>

      <DisclosurePanel eyebrow="decision details" title="How the result formed">
        <div className="flex-wrap items-center gap-sm hidden md:flex">
          <div className="ui-flow-step">
            <p className="ui-item-title">Primary marker</p>
            <p className="ui-item-body-brand">
              {primary ? primary.rsid : 'None'}
            </p>
          </div>
          <span className="ui-flow-arrow">-&gt;</span>
          <div className="ui-flow-step">
            <p className="ui-item-title">Genotype</p>
            <p className="ui-item-body-brand">
              {primary
                ? (primary.genotype ?? formatStatusLabel(primary.status))
                : 'Not interpreted'}
            </p>
          </div>
          <span className="ui-flow-arrow">-&gt;</span>
          <div className="ui-flow-step">
            <p className="ui-item-title">Outcome</p>
            <p className="ui-item-body-brand">
              {analysis.result_content.label}
            </p>
          </div>
        </div>

        <div className="ui-section-content-grid">
          {analysis.result_explanation.map((entry, index) => (
            <div key={`${index}-${entry.title}`} className="ui-panel-subtle">
              <p className="ui-item-title">{entry.title}</p>
              <p className="ui-item-body">{entry.body}</p>
            </div>
          ))}
        </div>
      </DisclosurePanel>

      {trait.sources.length > 0 ? (
        <DisclosurePanel eyebrow="references" title="Sources">
          <div className="ui-section-content-grid">
            {trait.sources.map((source, index) => (
              <SourceLink key={`${index}-${source.name}`} source={source} />
            ))}
          </div>
        </DisclosurePanel>
      ) : null}
    </>
  );
}

export default TraitAnalysisView;
