import { useId, useRef } from 'react';

import { useConfirm } from '../../context/ConfirmContext';
import type { DraftPlacement } from '../../types/api';
import { genotypesOf, renameLinks } from '../../utils/entryFields';
import {
  COPY_KEYS,
  COPY_WORDS,
  EDUCATIONAL,
  countedAllele,
  type ManualDraft,
  type Marker,
  type Outcome,
  UNAVAILABLE,
  emptyMarker,
  emptyOutcome,
  rulesFrom,
  settle,
  syncedRows,
  withCountedAllele,
} from '../../utils/manualDraft';
import { slugify } from '../../utils/suggestions';
import Button from '../Button';
import Dropdown from '../Dropdown';
import { useListKeys } from '../../hooks/useEditorReset';
import { Field, LinkButton, SavedReset } from './EditorParts';
import GroupFindings from './GroupFindings';

type Update = (update: (current: ManualDraft) => ManualDraft) => void;

type Props = {
  draft: ManualDraft;
  onChange: Update;
  findings: { id: string; name: string }[];
};

const BUILDS: DraftPlacement['genome_build'][] = ['GRCh37', 'GRCh38'];

function markerKey(marker: Marker) {
  return marker.rsid.trim().toLowerCase();
}

// A key no other marker has: links and the primary marker may follow it.
function isFreeKey(key: string, markers: Marker[], index: number) {
  return (
    key !== '' &&
    !markers.some(
      (item, position) => position !== index && markerKey(item) === key,
    )
  );
}

function isRsid(text: string) {
  return /^rs\d+$/i.test(text.trim());
}

function resultName(key: string, outcome: Outcome) {
  if (key === UNAVAILABLE) {
    return 'Couldn’t read your DNA';
  }
  return outcome.label || key;
}

// One marker: rsID, gene, summary, two alleles, the position on each genome
// build, and, once both alleles are typed, its three genotype rows.
function MarkerCard({
  draft,
  index,
  onChange,
  findings,
  onRemoved,
}: Props & { index: number; onRemoved: () => void }) {
  const ids = useId();
  const ask = useConfirm();
  const marker = draft.markers[index];
  // The last key of this marker that no other marker had (see setRsid).
  const lastKey = useRef(markerKey(marker));
  const where = `markers.${markerKey(marker) || `#${index + 1}`}`;
  const isPrimary =
    draft.interpretation.strategy === 'decision_table' &&
    markerKey(marker) !== '' &&
    markerKey(marker) === draft.interpretation.primary_marker.toLowerCase();
  const outcomes = Object.entries(draft.interpretation.outcomes).filter(
    ([key]) => key !== UNAVAILABLE && key !== EDUCATIONAL,
  );
  // The marker that decides counts the copies of one of its alleles; its
  // rows follow from that, as in the pipeline.
  const counted = isPrimary ? countedAllele(marker) : '';

  function change(update: (current: Marker) => Marker) {
    onChange((current) =>
      settle({
        ...current,
        markers: current.markers.map((item, position) =>
          position === index ? update(item) : item,
        ),
      }),
    );
  }

  // The links and the primary marker follow the rsID while it is typed. While
  // it is empty or the same as another marker's, they wait under the last
  // free key and follow again once the rsID is free.
  function setRsid(text: string) {
    const rsid = text.trim();
    onChange((current) => {
      const own = markerKey(current.markers[index]);
      const old = isFreeKey(own, current.markers, index)
        ? own
        : lastKey.current;
      const next = rsid.toLowerCase();
      const markers = current.markers.map((item, position) =>
        position === index ? { ...item, rsid } : item,
      );
      if (!old || !isFreeKey(next, markers, index)) {
        lastKey.current = old;
        // Not settle: that would drop the links that wait.
        const waiting = { ...current, markers };
        return {
          ...waiting,
          interpretation: {
            ...waiting.interpretation,
            rules: rulesFrom(waiting),
          },
        };
      }
      lastKey.current = next;
      const primary = current.interpretation.primary_marker.toLowerCase();
      return settle({
        ...current,
        markers,
        interpretation: {
          ...current.interpretation,
          primary_marker:
            primary === old ? next : current.interpretation.primary_marker,
        },
        citations: renameLinks(
          current.citations,
          `markers.${old}`,
          `markers.${next}`,
        ),
      });
    });
  }

  function setAllele(position: 0 | 1, letter: string) {
    change((current) => {
      const alleles = [current.alleles[0] ?? '', current.alleles[1] ?? ''];
      alleles[position] = letter.trim().toUpperCase().slice(0, 1);
      const next = {
        ...current,
        alleles: alleles.filter(Boolean).length ? alleles : [],
      };
      return { ...next, genotype_meanings: syncedRows(next) };
    });
  }

  function setPlacement(
    build: DraftPlacement['genome_build'],
    field: 'chromosome' | 'position',
    text: string,
  ) {
    change((current) => {
      const old = current.placements.find((p) => p.genome_build === build) ?? {
        genome_build: build,
        chromosome: '',
        position: null,
      };
      const value =
        field === 'position'
          ? text.trim() === ''
            ? null
            : Number(text.replace(/\D/g, '')) || null
          : text.trim();
      const placement = { ...old, [field]: value };
      const others = current.placements.filter((p) => p.genome_build !== build);
      const empty = !placement.chromosome && !placement.position;
      return {
        ...current,
        placements: empty
          ? others
          : [...others, placement].sort((a, b) =>
              a.genome_build.localeCompare(b.genome_build),
            ),
      };
    });
  }

  function setRow(
    genotype: string,
    field: 'meaning' | 'effect' | 'outcome',
    value: string,
  ) {
    change((current) => ({
      ...current,
      genotype_meanings: current.genotype_meanings.map((row) =>
        row.genotype === genotype
          ? { ...row, [field]: field === 'outcome' ? value || null : value }
          : row,
      ),
    }));
  }

  async function remove() {
    const yes = await ask({
      title: `Remove ${marker.rsid || 'this marker'}?`,
      message: 'Its genotype rows and links go with it.',
      confirmLabel: 'Remove',
      danger: true,
    });
    if (!yes) {
      return;
    }
    onChange((current) =>
      settle({
        ...current,
        markers: current.markers.filter((_, position) => position !== index),
        interpretation: {
          ...current.interpretation,
          primary_marker: isPrimary
            ? ''
            : current.interpretation.primary_marker,
        },
      }),
    );
    onRemoved();
  }

  const placement = (build: DraftPlacement['genome_build']) =>
    marker.placements.find((p) => p.genome_build === build);
  const rows = marker.genotype_meanings;
  const hasRows = genotypesOf(marker.alleles).length === 3;

  return (
    <div className="ui-panel-subtle grid min-w-0 gap-sm" data-path={where}>
      <div className="flex flex-wrap items-center justify-between gap-sm">
        <p className="ui-item-title">
          {marker.rsid || `Marker ${index + 1}`}
          {isPrimary ? (
            <span className="ui-badge ml-2xs">decides the result</span>
          ) : null}
        </p>
        <div className="flex flex-wrap items-center gap-2xs">
          <SavedReset
            label={`marker ${marker.rsid || index + 1}`}
            value={marker}
            onReset={(saved) => change(() => saved)}
          />
          {draft.interpretation.strategy === 'decision_table' &&
          !isPrimary &&
          markerKey(marker) ? (
            <Button
              variant="secondary"
              onClick={() =>
                onChange((current) =>
                  settle({
                    ...current,
                    markers: current.markers.map((item, position) =>
                      position === index
                        ? withCountedAllele(item, countedAllele(item))
                        : item,
                    ),
                    interpretation: {
                      ...current.interpretation,
                      primary_marker: markerKey(marker),
                    },
                  }),
                )
              }
            >
              Make it decide
            </Button>
          ) : null}
          <Button variant="secondary" onClick={() => void remove()}>
            Remove
          </Button>
        </div>
      </div>
      <div className="grid gap-sm @md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="grid gap-4xs" data-path={`${where}.rsid`}>
          <Field
            label="rsID"
            rows={1}
            path={markerKey(marker) ? `${where}.rsid` : undefined}
            value={marker.rsid}
            placeholder="e.g. rs17822931"
            onChange={setRsid}
          />
          {isRsid(marker.rsid) ? (
            <a
              className="ui-link text-xs"
              href={`https://www.ncbi.nlm.nih.gov/snp/${marker.rsid.trim().toLowerCase()}`}
              target="_blank"
              rel="noopener noreferrer"
            >
              open in dbSNP ↗
            </a>
          ) : null}
        </div>
        <Field
          label="Gene"
          rows={1}
          path={markerKey(marker) ? `${where}.gene` : undefined}
          value={marker.gene}
          onChange={(gene) => change((current) => ({ ...current, gene }))}
        />
      </div>
      <Field
        label="Summary"
        rows={2}
        path={markerKey(marker) ? `${where}.summary` : undefined}
        value={marker.summary}
        onChange={(summary) => change((current) => ({ ...current, summary }))}
      />
      <div className="grid gap-4xs" data-path={`${where}.alleles`}>
        <div className="flex items-center justify-between gap-2xs">
          <span className="ui-filter-label">Alleles</span>
          {markerKey(marker) ? (
            <LinkButton
              path={`${where}.alleles`}
              label={`${marker.rsid} alleles`}
            />
          ) : null}
        </div>
        <div className="flex gap-sm">
          {([0, 1] as const).map((position) => (
            <input
              key={position}
              aria-label={`${marker.rsid || 'Marker'} allele ${position + 1}`}
              className="ui-search-input w-16 text-center font-mono font-normal uppercase"
              maxLength={1}
              value={marker.alleles[position] ?? ''}
              placeholder={position === 0 ? 'C' : 'T'}
              onChange={(event) => setAllele(position, event.target.value)}
            />
          ))}
        </div>
      </div>
      {BUILDS.map((build) => (
        <div
          key={build}
          className="grid gap-4xs"
          data-path={`${where}.placements.${build}`}
        >
          <div className="flex items-center justify-between gap-2xs">
            <span className="ui-filter-label">{build}</span>
            {markerKey(marker) && placement(build) ? (
              <LinkButton
                path={`${where}.placements.${build}`}
                label={`${marker.rsid} ${build} position`}
              />
            ) : null}
          </div>
          <div className="grid grid-cols-[5rem_minmax(0,1fr)] gap-sm">
            <input
              aria-label={`${build} chromosome`}
              className="ui-search-input font-normal"
              placeholder="chr"
              value={placement(build)?.chromosome ?? ''}
              onChange={(event) =>
                setPlacement(build, 'chromosome', event.target.value)
              }
            />
            <input
              aria-label={`${build} position`}
              className="ui-search-input font-normal"
              placeholder="position"
              inputMode="numeric"
              value={placement(build)?.position ?? ''}
              onChange={(event) =>
                setPlacement(build, 'position', event.target.value)
              }
            />
          </div>
        </div>
      ))}
      {hasRows && isPrimary ? (
        <div className="ui-filter-label max-w-[24rem]">
          <label htmlFor={`${ids}-counted`}>
            Counted allele (decides the result)
          </label>
          <Dropdown
            id={`${ids}-counted`}
            value={counted}
            placeholder="Choose…"
            onChange={(allele) =>
              change((current) => withCountedAllele(current, allele))
            }
            options={marker.alleles
              .filter(Boolean)
              .map((allele) => ({ value: allele, label: allele }))}
          />
          <p className="ui-detail-note font-normal">
            Each genotype gets the result for its number of copies of this
            allele: no copies, one copy or two copies.
          </p>
        </div>
      ) : null}
      {hasRows ? (
        <div className="grid gap-sm" data-path={`${where}.genotype_meanings`}>
          {rows.map((row) => (
            <div
              key={row.genotype}
              className="grid min-w-0 gap-sm rounded-sm border border-border p-sm @2xl:grid-cols-[4rem_minmax(0,1fr)_minmax(0,1fr)_minmax(0,10rem)]"
              data-path={`${where}.genotypes.${row.genotype}`}
            >
              <p className="ui-item-title font-mono">{row.genotype}</p>
              <Field
                label="Meaning"
                rows={2}
                path={`${where}.genotypes.${row.genotype}.meaning`}
                value={row.meaning}
                onChange={(value) => setRow(row.genotype, 'meaning', value)}
              />
              <Field
                label="Effect"
                rows={2}
                path={`${where}.genotypes.${row.genotype}.effect`}
                value={row.effect}
                onChange={(value) => setRow(row.genotype, 'effect', value)}
              />
              {draft.interpretation.strategy === 'decision_table' ? (
                <div
                  className="ui-filter-label"
                  data-path={isPrimary ? `rules.${row.genotype}` : undefined}
                >
                  <label htmlFor={`${ids}-${row.genotype}`}>
                    {isPrimary ? 'Result' : 'Points to'}
                  </label>
                  {isPrimary ? (
                    <p
                      id={`${ids}-${row.genotype}`}
                      className="text-sm font-normal text-content wrap-anywhere"
                    >
                      {counted && row.outcome
                        ? `→ ${
                            draft.interpretation.outcomes[
                              row.outcome
                            ]?.label.trim() || 'no label yet'
                          } (${(COPY_WORDS[row.outcome] ?? row.outcome).toLowerCase()})`
                        : 'no result yet: choose the counted allele'}
                    </p>
                  ) : (
                    <Dropdown
                      id={`${ids}-${row.genotype}`}
                      value={row.outcome ?? ''}
                      onChange={(value) =>
                        setRow(row.genotype, 'outcome', value)
                      }
                      placeholder="—"
                      options={[
                        { value: '', label: '—' },
                        ...outcomes.map(([key, outcome]) => ({
                          value: key,
                          label: COPY_WORDS[key]
                            ? `${COPY_WORDS[key]}${outcome.label.trim() ? ` · ${outcome.label}` : ''}`
                            : resultName(key, outcome),
                        })),
                      ]}
                    />
                  )}
                  {isPrimary && counted && row.outcome ? (
                    <LinkButton
                      path={`rules.${row.genotype}`}
                      label={`rule for ${row.genotype}`}
                    />
                  ) : null}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      ) : (
        <p className="ui-detail-note">
          Type both alleles to write the three genotype rows.
        </p>
      )}
      <GroupFindings
        label={`the marker ${marker.rsid || '(no rsID yet)'}`}
        ids={marker.finding_ids}
        findings={findings}
        required
        onChange={(finding_ids) =>
          change((current) => ({ ...current, finding_ids }))
        }
      />
    </div>
  );
}

export function MarkersEditor({ draft, onChange, findings }: Props) {
  // A removed marker takes its key along: the cards after it keep theirs.
  const list = useListKeys(draft.markers.length);
  return (
    <>
      {draft.markers.map((_, index) => (
        <MarkerCard
          key={list.keys[index]}
          draft={draft}
          index={index}
          onChange={onChange}
          findings={findings}
          onRemoved={() =>
            list.reorder(
              draft.markers
                .map((__, position) => position)
                .filter((position) => position !== index),
            )
          }
        />
      ))}
      <div>
        <Button
          variant="secondary"
          onClick={() =>
            onChange((current) => ({
              ...current,
              markers: [...current.markers, emptyMarker()],
            }))
          }
        >
          + Add marker
        </Button>
      </div>
    </>
  );
}

// "Fast" -> "fast", "fast_2" when taken. The fixed keys are never given to a
// result, and a label with no letter or digit keeps the key the result has.
function keyFor(label: string, taken: string[], own: string) {
  const base = /[a-z0-9]/i.test(label) ? slugify(label) : own || 'result';
  let key = base;
  let number = 2;
  while (
    key === UNAVAILABLE ||
    key === EDUCATIONAL ||
    (taken.includes(key) && key !== own)
  ) {
    key = `${base}_${number}`;
    number += 1;
  }
  return key;
}

export function ResultsEditor({ draft, onChange, findings }: Props) {
  const ids = useId();
  const ask = useConfirm();
  const educational = draft.interpretation.strategy === 'educational';
  const entries = Object.entries(draft.interpretation.outcomes).sort(
    ([a], [b]) => Number(a === UNAVAILABLE) - Number(b === UNAVAILABLE),
  );

  function setOutcome(key: string, change: Partial<Outcome>) {
    onChange((current) => {
      const outcome = { ...current.interpretation.outcomes[key], ...change };
      // The copy results keep their keys, as in the pipeline: only their
      // labels change.
      const fixed =
        key === UNAVAILABLE ||
        key === EDUCATIONAL ||
        (COPY_KEYS as readonly string[]).includes(key);
      const newKey =
        change.label !== undefined && !fixed
          ? keyFor(
              change.label,
              Object.keys(current.interpretation.outcomes),
              key,
            )
          : key;
      // A new key keeps the result's place, its rows and its links.
      const outcomes = Object.fromEntries(
        Object.entries(current.interpretation.outcomes).map(([name, item]) =>
          name === key ? [newKey, outcome] : [name, item],
        ),
      );
      const markers =
        newKey === key
          ? current.markers
          : current.markers.map((marker) => ({
              ...marker,
              genotype_meanings: marker.genotype_meanings.map((row) =>
                row.outcome === key ? { ...row, outcome: newKey } : row,
              ),
            }));
      return settle({
        ...current,
        markers,
        interpretation: { ...current.interpretation, outcomes },
        citations: renameLinks(
          current.citations,
          `outcomes.${key}`,
          `outcomes.${newKey}`,
        ),
      });
    });
  }

  async function setStrategy(next: 'decision_table' | 'educational') {
    if (next === draft.interpretation.strategy) {
      return;
    }
    const yes = await ask(
      next === 'educational'
        ? {
            title: 'Educational only?',
            message:
              'One result for everyone, no genotype decides. The results written so far are removed.',
            confirmLabel: 'Make it educational',
            danger: true,
          }
        : {
            title: 'Let genotypes decide the result?',
            message:
              'The educational result is removed and the three results (no copies, one copy, two copies) come back empty.',
            confirmLabel: 'Use genotypes',
          },
    );
    if (!yes) {
      return;
    }
    onChange((current) =>
      settle({
        ...current,
        markers: current.markers.map((marker) => ({
          ...marker,
          genotype_meanings: marker.genotype_meanings.map((row) => ({
            ...row,
            outcome: null,
          })),
        })),
        interpretation: {
          strategy: next,
          primary_marker:
            next === 'decision_table'
              ? (current.markers[0]?.rsid.toLowerCase() ?? '')
              : '',
          rules: [],
          outcomes:
            next === 'educational'
              ? { [EDUCATIONAL]: emptyOutcome('uncertain') }
              : {
                  ...Object.fromEntries(
                    COPY_KEYS.map((key) => [key, emptyOutcome()]),
                  ),
                  [UNAVAILABLE]: emptyOutcome('uncertain'),
                },
        },
      }),
    );
  }

  const rules = draft.interpretation.rules;

  return (
    <>
      <div
        className="flex flex-wrap gap-sm"
        role="radiogroup"
        aria-label="Kind of result"
      >
        {(
          [
            ['decision_table', 'A genotype decides the result'],
            ['educational', 'Educational only (no personal result)'],
          ] as const
        ).map(([value, text]) => (
          <label
            key={value}
            className="flex items-center gap-2xs text-sm text-content"
          >
            <input
              type="radio"
              name={`${ids}-strategy`}
              className="ui-radio"
              checked={draft.interpretation.strategy === value}
              onChange={() => void setStrategy(value)}
            />
            {text}
          </label>
        ))}
      </div>
      {!educational ? (
        <p className="ui-detail-note" data-path="rules">
          Rules:{' '}
          {rules.length > 0
            ? rules
                .map((rule) => `${rule.genotype} → ${rule.outcome}`)
                .join(', ')
            : 'none yet'}
          . Set them with the Result of each genotype row of the marker that
          decides
          {draft.interpretation.primary_marker
            ? ` (${draft.interpretation.primary_marker})`
            : ''}
          .
        </p>
      ) : null}
      {entries.map(([key, outcome], position) => {
        const fixed = key === UNAVAILABLE || key === EDUCATIONAL;
        const copies = COPY_WORDS[key];
        const where = `outcomes.${key}`;
        return (
          <div
            // By place, not by key: the key follows the label as it is typed,
            // and a new React key would remount the card and drop the focus.
            key={fixed ? key : `result-${position}`}
            className="ui-panel-subtle grid min-w-0 gap-sm"
            data-path={where}
          >
            <div className="flex flex-wrap items-center justify-between gap-sm">
              <SavedReset
                label={`result “${resultName(key, outcome)}”`}
                value={outcome}
                onReset={(saved) => setOutcome(key, saved)}
              />
              <p className="ui-item-title">
                {copies ? (
                  <>
                    {copies}
                    {outcome.label.trim() ? ` · ${outcome.label}` : ''}
                  </>
                ) : (
                  <>
                    {resultName(key, outcome)}{' '}
                    <span className="ui-detail-note font-mono">{key}</span>
                  </>
                )}
                {fixed ? (
                  <span className="ui-badge ml-2xs">required</span>
                ) : null}
              </p>
            </div>
            <Field
              label={
                copies
                  ? 'Label (two results may share one, e.g. “Slow”)'
                  : 'Label'
              }
              rows={1}
              path={`${where}.label`}
              value={outcome.label}
              onChange={(label) => setOutcome(key, { label })}
            />
            <Field
              label="Headline"
              rows={2}
              path={`${where}.headline`}
              value={outcome.headline}
              onChange={(headline) => setOutcome(key, { headline })}
            />
            <Field
              label="Headline tooltip"
              rows={2}
              path={`${where}.headline_tooltip`}
              value={outcome.headline_tooltip}
              onChange={(value) => setOutcome(key, { headline_tooltip: value })}
            />
            <Field
              label="Card tooltip"
              rows={2}
              path={`${where}.card_tooltip`}
              value={outcome.card_tooltip}
              onChange={(value) => setOutcome(key, { card_tooltip: value })}
            />
            <Field
              label="Summary"
              rows={3}
              path={`${where}.outcome_summary`}
              value={outcome.outcome_summary}
              onChange={(value) => setOutcome(key, { outcome_summary: value })}
            />
            <GroupFindings
              label={`the result “${resultName(key, outcome)}”`}
              ids={outcome.finding_ids}
              findings={findings}
              onChange={(finding_ids) => setOutcome(key, { finding_ids })}
            />
          </div>
        );
      })}
    </>
  );
}
