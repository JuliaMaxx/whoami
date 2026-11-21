import { useState } from 'react';

import type { Seed } from '../../types/api';
import { capitalize } from '../../utils/formatLabels';
import Button from '../Button';

type Row = { label: string; value: string };

// A seed as the rows a curator reads, empty parts left out. The papers per
// search belong to the run, not to the seed file.
function seedRows(seed: Seed, limit?: number | null): Row[] {
  const list = (items: string[] | undefined) => (items ?? []).join(', ');
  const effect = seed.effect;
  const results = effect?.results;
  const aliases = Object.entries(seed.allele_aliases ?? {}).flatMap(
    ([rsid, names]) =>
      Object.entries(names).map(
        ([name, letter]) => `${rsid} ${name} = ${letter}`,
      ),
  );
  const rows: Row[] = [
    { label: 'Name', value: seed.name },
    { label: 'Category', value: capitalize(seed.category) },
    { label: 'Markers', value: list(seed.rsids) },
    {
      label: 'Effect allele',
      value: effect ? `${effect.rsid} ${effect.allele}` : '',
    },
    {
      label: 'Results',
      value: results
        ? `no copies: ${results.no_copies.label} · one copy: ${results.one_copy.label} · two copies: ${results.two_copies.label}`
        : '',
    },
    { label: 'Effect paper', value: effect?.pmid ? `PMID ${effect.pmid}` : '' },
    { label: 'Trait phrases', value: list(seed.phenotype_terms) },
    { label: 'Other names', value: list(seed.synonyms) },
    { label: 'Search keywords', value: list(seed.keywords) },
    { label: 'GWAS terms', value: list(seed.gwas_terms) },
    { label: 'Allele names', value: aliases.join(', ') },
    { label: 'Must-read papers', value: list(seed.pmids) },
    {
      label: 'Papers per search',
      value: limit ? String(limit) : '',
    },
  ];
  return rows.filter((row) => row.value);
}

// Whether two seeds would make the same run (the papers per search aside).
function sameSeed(a: Seed | null | undefined, b: Seed | null | undefined) {
  if (!a || !b) {
    return false;
  }
  return JSON.stringify(seedRows(a)) === JSON.stringify(seedRows(b));
}

type Props = {
  seed: Seed;
  limit?: number | null;
  // The trait's seed now (what the next run starts from), or null.
  current: Seed | null;
  // Rows that differ from this seed are marked (the other compared run).
  against?: Seed | null;
  // "Use this seed": makes it the trait's seed. Absent: no button.
  onUse?: () => void;
  busy?: boolean;
  // Unfolded from the start (the Compare columns); folded on a run card.
  defaultOpen?: boolean;
};

// The seed a run started from, as its own block: whether it is still the
// trait's seed, each part on its own row, the parts that differ marked, and
// a way to take it as the trait's seed again.
function RunSeed({
  seed,
  limit,
  current,
  against,
  onUse,
  busy = false,
  defaultOpen = false,
}: Props) {
  const [withCurrent, setWithCurrent] = useState(false);
  const latest = sameSeed(seed, current);
  const other = withCurrent ? current : (against ?? null);
  const otherRows = other ? seedRows(other) : null;
  const rows = seedRows(seed, limit);
  // Rows the other seed has and this one lacks show too, as "not set".
  const missing = otherRows
    ? otherRows.filter(
        (row) =>
          row.label !== 'Papers per search' &&
          !rows.some((own) => own.label === row.label),
      )
    : [];
  // What differs from the trait's seed, named on the folded line.
  const currentRows = current ? seedRows(current) : [];
  const changed = current
    ? [...new Set([...rows, ...currentRows].map((row) => row.label))].filter(
        (label) =>
          label !== 'Papers per search' &&
          rows.find((row) => row.label === label)?.value !==
            currentRows.find((row) => row.label === label)?.value,
      )
    : [];

  return (
    <details
      className="ui-fold ui-panel-subtle mt-sm min-w-0"
      open={defaultOpen}
    >
      <summary className="flex cursor-pointer flex-wrap items-center gap-2xs">
        <span className="ui-eyebrow">seed of this run</span>
        {current ? (
          <span
            className={`ui-result-badge ${latest ? 'ui-badge-success' : 'ui-badge-warning'}`}
            title={
              latest
                ? 'The trait’s seed is still this one.'
                : 'The trait’s seed has changed since this run.'
            }
          >
            {latest ? 'Latest seed' : 'Older seed'}
          </span>
        ) : null}
        {!latest && changed.length > 0 ? (
          <span className="ui-detail-note min-w-0 wrap-anywhere">
            {changed.join(', ')} differ
          </span>
        ) : null}
      </summary>
      <div className="mt-xs flex flex-wrap gap-2xs">
        {current && !latest ? (
          <Button
            variant="secondary"
            aria-pressed={withCurrent}
            onClick={() => setWithCurrent((on) => !on)}
          >
            {withCurrent
              ? 'Hide the differences'
              : 'Compare with the current seed'}
          </Button>
        ) : null}
        {onUse && !latest ? (
          <Button variant="secondary" disabled={busy} onClick={onUse}>
            Use this seed
          </Button>
        ) : null}
      </div>
      <dl className="mt-xs grid gap-3xs text-sm sm:grid-cols-[10rem_minmax(0,1fr)]">
        {rows.map((row) => {
          const theirs = otherRows?.find((item) => item.label === row.label);
          const differs =
            otherRows !== null &&
            row.label !== 'Papers per search' &&
            theirs?.value !== row.value;
          return (
            <div
              key={row.label}
              className={`contents ${differs ? '[&>*]:bg-warning-soft' : ''}`}
            >
              <dt className="rounded-xs px-2xs text-content-subtle">
                {row.label}
              </dt>
              <dd className="min-w-0 rounded-xs px-2xs text-content wrap-anywhere">
                {row.value}
                {differs && withCurrent ? (
                  <span className="block text-xs text-content-subtle">
                    now: {theirs?.value || 'not set'}
                  </span>
                ) : null}
              </dd>
            </div>
          );
        })}
        {missing.map((row) => (
          <div key={row.label} className="contents [&>*]:bg-warning-soft">
            <dt className="rounded-xs px-2xs text-content-subtle">
              {row.label}
            </dt>
            <dd className="min-w-0 rounded-xs px-2xs text-content-faint wrap-anywhere">
              not set
              {withCurrent ? (
                <span className="block text-xs text-content-subtle">
                  now: {row.value}
                </span>
              ) : null}
            </dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

export default RunSeed;
