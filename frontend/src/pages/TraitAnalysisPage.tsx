import { Navigate, useNavigate, useParams } from 'react-router-dom';

import ResultToneBadge from '../components/ResultToneBadge';
import LinkButton from '../components/LinkButton';
import StatPill from '../components/StatPill';
import TraitDetailRsidCard from '../components/TraitDetailRsidCard';
import { useAnalysisSession } from '../context/useAnalysisSession';
import {
  formatEvidenceLabel,
  formatMarkersFound,
  formatStatusLabel,
} from '../utils/formatLabels';
import DisclosurePanel from '../components/DisclosurePanel';
import Button from '../components/Button';
import SourceLink from '../components/SourceLink';
import useTraitDetailAnalysis from '../hooks/useTraitDetailAnalysis';

function TraitAnalysisPage() {
  const { traitId = '' } = useParams();
  const { selectedFile } = useAnalysisSession();
  const navigate = useNavigate();
  const fileForDetail = selectedFile;
  const { traitDetail, errorMessage, isLoading } = useTraitDetailAnalysis(
    fileForDetail,
    traitId,
  );

  const handleBack = () => {
    if (window.history.length > 1) {
      navigate(-1);
      return;
    }

    navigate('/analysis');
  };

  if (!traitId) {
    return <Navigate to="/analysis" replace />;
  }

  if (!selectedFile) {
    return <Navigate to="/" replace />;
  }

  if (isLoading) {
    return <div className="ui-empty-state">Loading trait detail...</div>;
  }

  if (errorMessage) {
    return (
      <div className="ui-panel-error flex justify-between items-center">
        <p>{errorMessage}</p>
        <Button onClick={handleBack}>Go back</Button>
      </div>
    );
  }

  if (traitDetail === null || Object.keys(traitDetail).length === 0) {
    return (
      <div className="ui-empty-state flex justify-between items-center">
        <p>No detail available for this trait.</p>
        <Button onClick={handleBack}>Go back</Button>
      </div>
    );
  }

  const trait = traitDetail.trait;
  const analysis = traitDetail.analysis;
  const primary = analysis.markers.find((marker) => marker.role === 'primary');

  return (
    <div className="ui-page-stack">
      <div className="ui-page-toolbar">
        <div>
          <Button
            type="button"
            variant="secondary"
            onClick={handleBack}
            className="mr-sm"
          >
            Go back
          </Button>
          <LinkButton to={`/traits/${trait.id}`} variant="secondary">
            See full trait breakdown
          </LinkButton>
        </div>
        <p className="ui-paragraph-faint">{selectedFile.name}</p>
      </div>

      <section className="ui-panel-gradient">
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
            <h1 className="ui-detail-title">
              {analysis.result_content.headline}
            </h1>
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
            {trait.practical_takeaway.map((entry) => (
              <article key={entry.title} className="ui-panel-subtle">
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
            {analysis.upload.diagnostics.slice(0, 5).map((note) => (
              <li key={note} className="ui-item-body-faint">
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
          {analysis.result_explanation.map((entry) => (
            <div key={entry.title} className="ui-panel-subtle">
              <p className="ui-item-title">{entry.title}</p>
              <p className="ui-item-body">{entry.body}</p>
            </div>
          ))}
        </div>
      </DisclosurePanel>

      {trait.sources.length > 0 ? (
        <DisclosurePanel eyebrow="references" title="Sources">
          <div className="ui-section-content-grid">
            {trait.sources.map((source) => (
              <SourceLink
                key={`${source.name}-${source.url}`}
                source={source}
              />
            ))}
          </div>
        </DisclosurePanel>
      ) : null}
    </div>
  );
}

export default TraitAnalysisPage;
