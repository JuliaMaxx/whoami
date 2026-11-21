import { Link } from 'react-router-dom';
import type { MarkerAnalysis, TraitMarker } from '../types/api';
import { formatRoleLabel, formatStatusLabel } from '../utils/formatLabels';
import StatPill from './StatPill';

type Props = {
  analysis: MarkerAnalysis;
  marker: TraitMarker;
  // False: the same card without the link to the rsID page (curator preview).
  linked?: boolean;
};

function matchTone(status: MarkerAnalysis['status']) {
  if (status === 'found') {
    return 'ui-badge-success';
  }
  if (status === 'missing') {
    return 'ui-badge-warning';
  }
  return 'ui-badge-danger';
}

function TraitDetailRsidCard({ analysis, marker, linked = true }: Props) {
  const knownGenotypes = marker.genotype_meanings.map(
    (meaning) => meaning.genotype,
  );
  const meaning =
    analysis.meaning ??
    (analysis.status === 'missing'
      ? 'No genotype was available to interpret.'
      : 'The call could not be interpreted, so no meaning is shown.');

  const article = (
    <article
      className={linked ? 'ui-card-link' : 'ui-card-static'}
      data-tooltip-boundary
    >
      <div className="flex flex-wrap items-center justify-between gap-md">
        <div>
          <div className="flex items-center gap-sm">
            <div className="ui-paragraph-subtle">{analysis.rsid}</div>
            <span className={`ui-result-badge ${matchTone(analysis.status)}`}>
              {formatStatusLabel(analysis.status)}
            </span>
          </div>
          <h3 className="ui-paragraph-strong mt-2xs">{marker.gene}</h3>
        </div>
        <div className="flex flex-wrap gap-sm">
          <StatPill
            label="Your genotype"
            value={analysis.genotype ?? 'Not available'}
            tooltip="This is the genotype found in your uploaded DNA file for this rsID, written with its two forward-strand alleles in a fixed order."
          />
          {knownGenotypes.length > 0 ? (
            <StatPill
              label="Known genotypes"
              value={knownGenotypes.join(', ')}
              tooltip="These are the genotypes this trait entry has reviewed wording for."
            />
          ) : null}
        </div>
      </div>

      <div className="mt-md grid gap-md lg:grid-cols-2">
        <div className="ui-panel-subtle">
          <p className="ui-eyebrow">what this marker is</p>
          <p className="ui-item-title-subtle">{marker.description}</p>
          <p className="ui-item-body-faint">{analysis.status_explanation}</p>
        </div>

        <div className="ui-panel-accent">
          <p className="ui-eyebrow-accent">what your genotype means</p>
          <p className="ui-item-title-subtle">{meaning}</p>
          <p className="ui-item-body-faint">
            {analysis.role === 'primary'
              ? 'This marker decides the outcome through the reviewed decision table.'
              : 'This marker is reported as context only and never changes the outcome.'}
          </p>
        </div>
      </div>

      <div className="ui-pill-collection">
        {analysis.effect ? (
          <StatPill
            label="Effect"
            value={analysis.effect}
            tone="accent"
            tooltip="The direction this genotype is associated with in the included research."
          />
        ) : null}
        <StatPill
          label="Role"
          value={formatRoleLabel(analysis.role)}
          tone={analysis.role === 'primary' ? 'accent' : 'default'}
          tooltip="Primary markers decide the outcome; context markers are only reported as agreeing or disagreeing."
        />
        {analysis.agreement ? (
          <StatPill
            label="Agreement"
            value={analysis.agreement === 'agrees' ? 'Agrees' : 'Disagrees'}
            tooltip="Whether this context marker's genotype points to the same outcome as the primary marker."
          />
        ) : null}
        {analysis.genome_build ? (
          <StatPill
            label="Build"
            value={analysis.genome_build}
            tooltip="The genome build confirmed by the marker's position in your file, not by the file header."
          />
        ) : null}
      </div>
    </article>
  );

  return linked ? (
    <Link to={`/rsids/${analysis.rsid}`}>{article}</Link>
  ) : (
    article
  );
}

export default TraitDetailRsidCard;
