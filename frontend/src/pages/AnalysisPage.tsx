import { Link, Navigate } from 'react-router-dom';
import { useState } from 'react';
import { useAnalysisSession } from '../context/useAnalysisSession';
import useTraitOverview from '../hooks/useTraitOverview';
import {
  filterAnalysisTraits,
  hasObservedMarker,
  type AnalysisFilters,
} from '../utils/searchFilters';
import { formatCatalogLabel, formatMarkersFound } from '../utils/formatLabels';

import StatPill from '../components/StatPill';
import TraitCard from '../components/TraitCard';
import Button from '../components/Button';
import LinkButton from '../components/LinkButton';
import FilterPanel from '../components/FilterPanel';

function AnalysisPage() {
  const { selectedFile, catalog } = useAnalysisSession();
  const { traits, upload, errorMessage, isLoading, retry } =
    useTraitOverview(selectedFile);

  const [filters, setFilters] = useState<AnalysisFilters>({
    query: '',
    likelihood: 'all',
    evidence: 'all',
    category: 'all',
  });

  if (!selectedFile) {
    return <Navigate to="/" replace />;
  }

  const likelihoods = [
    { value: 'all', label: 'All results' },
    { value: 'likely', label: 'Likely' },
    { value: 'less_likely', label: 'Less likely' },
    { value: 'uncertain', label: 'Uncertain' },
  ];

  const evidenceLevels = [
    { value: 'all', label: 'All evidence' },
    { value: 'strong', label: 'Strong' },
    { value: 'moderate', label: 'Moderate' },
    { value: 'limited', label: 'Limited' },
  ];

  const categories = [
    { value: 'all', label: 'All categories' },
    { value: 'nutrition', label: 'Nutrition' },
    { value: 'appearance', label: 'Appearance' },
    { value: 'health', label: 'Health' },
    { value: 'behavior', label: 'Behavior' },
  ];

  const shownTraits = traits.filter(hasObservedMarker);
  const visibleTraits = filterAnalysisTraits(traits, filters);
  const traitsWithResult = shownTraits.filter(
    (trait) =>
      trait.outcome !== 'unavailable' && trait.outcome !== 'educational',
  ).length;
  const markersFound = shownTraits.reduce(
    (sum, trait) => sum + trait.markers_found,
    0,
  );
  const markersTotal = shownTraits.reduce(
    (sum, trait) => sum + trait.markers_total,
    0,
  );

  const hasActiveFilters =
    filters.query !== '' ||
    filters.likelihood !== 'all' ||
    filters.evidence !== 'all' ||
    filters.category !== 'all';

  function resetFilters() {
    setFilters({
      query: '',
      likelihood: 'all',
      evidence: 'all',
      category: 'all',
    });
  }

  if (isLoading) {
    return (
      <div className="ui-empty-state">
        Reading your uploaded DNA and evaluating mapped traits...
      </div>
    );
  }

  if (errorMessage) {
    return (
      <div className="ui-panel-error flex justify-between items-center">
        <p>{errorMessage}</p>
        <Button onClick={() => void retry()}>Retry</Button>
      </div>
    );
  }

  if (traits.length === 0) {
    return (
      <div>
        <div className="ui-empty-state flex justify-between items-center flex-wrap gap-sm">
          The {formatCatalogLabel(catalog)} catalog has no approved traits yet,
          so nothing could be checked. Use the catalog switch in the header to
          view the other catalog.
          <LinkButton to="/" variant="secondary">
            Back to upload
          </LinkButton>
        </div>
      </div>
    );
  }

  const uploadNote = upload ? (
    <div className="ui-panel-subtle">
      <p className="ui-paragraph-faint">
        Read as {upload.provider_label}, {upload.rows_read} rows.
      </p>
      {upload.diagnostics.length > 0 ? (
        <ul className="mt-2xs grid gap-4xs">
          {upload.diagnostics.slice(0, 5).map((note) => (
            <li key={note} className="ui-item-body-faint">
              {note}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  ) : null;

  if (shownTraits.length === 0) {
    return (
      <div className="ui-page-stack">
        <div className="ui-empty-state flex justify-between items-center flex-wrap gap-sm">
          No traits with usable rsIDs were found for this upload.
          <LinkButton to="/" variant="secondary">
            Try a different file
          </LinkButton>
        </div>
        {uploadNote}
      </div>
    );
  }

  return (
    <div className="ui-page-stack">
      <section
        className="ui-panel-gradient grid gap-xl grid-cols-1 lg:grid-cols-[auto_1fr]"
        data-tooltip-boundary
      >
        <div>
          <p className="ui-eyebrow">Trait analysis</p>
          <h1 className="ui-detail-title mb-lg">Trait analysis results.</h1>
          <p className="ui-detail-lede">
            Here are shown all the traits that could be checked using your
            uploaded DNA file. Each card below gives a quick read on one trait.
            Open any trait to see which rsIDs were found, which genotype was
            read, and how the reviewed decision table produced the outcome.
          </p>
          <p className="ui-detail-note">
            Educational, not medical advice. Every result is an association
            reported in the included research, not a certainty, and research can
            vary by study or population.
          </p>
        </div>
        <div className="ui-panel-subtle p-xl">
          <div className="flex justify-start items-center gap-sm">
            <p className="ui-paragraph-strong">
              Results for{' '}
              <Link to="/" className="ui-link">
                {selectedFile.name}
              </Link>
            </p>
          </div>

          {upload ? (
            <p className="ui-paragraph-faint">
              Read as {upload.provider_label}, {upload.rows_read} rows.
              {upload.lines_skipped > 0
                ? ` ${upload.lines_skipped} line${
                    upload.lines_skipped === 1 ? '' : 's'
                  } could not be read.`
                : ''}
            </p>
          ) : null}

          <div className="ui-pill-collection">
            <StatPill
              label="Shown traits"
              value={String(shownTraits.length)}
              tooltip="Only traits with at least one rsID found in your uploaded file are shown here."
            />
            <StatPill
              label="Traits with a result"
              value={String(traitsWithResult)}
              tone="accent"
              tooltip="Traits whose primary marker had a usable call, so a reviewed outcome could be shown."
            />
            <StatPill
              label="Markers found"
              value={formatMarkersFound(markersFound, markersTotal)}
              tooltip="How many of the shown traits' markers had a usable call in your uploaded DNA file."
            />
          </div>
        </div>
      </section>

      <FilterPanel
        searchValue={filters.query}
        onSearchChange={(query) =>
          setFilters((current) => ({
            ...current,
            query,
          }))
        }
        searchPlaceholder="Trait, keyword, rsID"
        hasActiveFilters={hasActiveFilters}
        onReset={resetFilters}
        filters={[
          {
            id: 'likelihood',
            label: 'Result',
            ariaLabel: 'Result filter',
            value: filters.likelihood,
            onChange: (likelihood) => {
              if (likelihoods.map((l) => l.value).includes(likelihood)) {
                setFilters((current) => ({
                  ...current,
                  likelihood: likelihood as typeof filters.likelihood,
                }));
              }
            },
            options: likelihoods,
          },
          {
            id: 'evidence',
            label: 'Evidence',
            ariaLabel: 'Evidence filter',
            value: filters.evidence,
            onChange: (evidence) => {
              if (evidenceLevels.map((e) => e.value).includes(evidence)) {
                setFilters((current) => ({
                  ...current,
                  evidence: evidence as typeof filters.evidence,
                }));
              }
            },
            options: evidenceLevels,
          },
          {
            id: 'category',
            label: 'Category',
            ariaLabel: 'Category filter',
            value: filters.category,
            onChange: (category) => {
              if (categories.map((c) => c.value).includes(category)) {
                setFilters((current) => ({
                  ...current,
                  category: category as typeof filters.category,
                }));
              }
            },
            options: categories,
          },
        ]}
      />

      {visibleTraits.length === 0 ? (
        <div className="ui-empty-state">
          No analysis traits match the current search and filters.
        </div>
      ) : null}

      <div className="grid gap-xl md:grid-cols-2">
        {visibleTraits.map((trait) => (
          <TraitCard key={trait.trait_id} trait={trait} />
        ))}
      </div>
    </div>
  );
}

export default AnalysisPage;
