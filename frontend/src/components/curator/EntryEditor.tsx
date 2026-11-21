import { useId, useState } from 'react';

import { FieldLinksContext } from '../../context/FieldLinksContext';
import type { EntryUpdate } from '../../hooks/useCuratorEntry';
import useEntryLinks from '../../hooks/useEntryLinks';
import type { EvidenceLevel, TraitEntry } from '../../types/api';
import {
  OUTCOME_FIELDS,
  coverageOf,
  groupReset,
  linksUnder,
  movedOrder,
  reorderLinks,
  withLinksUnder,
} from '../../utils/entryFields';
import { capitalize } from '../../utils/formatLabels';
import { isWide } from '../../utils/screen';
import Button from '../Button';
import Dropdown from '../Dropdown';
import { useListKeys } from '../../hooks/useEditorReset';
import {
  Field,
  FoldGroup,
  ItemTools,
  LinkButton,
  SavedReset,
} from './EditorParts';
import GroupFindings from './GroupFindings';
import SectionsEditor from './SectionsEditor';

// The run sets the level from a GWAS hit or the papers; the curator may
// correct it before approving.
const evidenceLevels: EvidenceLevel[] = ['strong', 'moderate', 'limited'];

type Props = {
  entry: TraitEntry;
  onChange: (update: EntryUpdate) => void;
};

type GroupId = 'basics' | 'texts' | 'results' | 'markers' | 'limitations';
const GROUPS: GroupId[] = [
  'basics',
  'texts',
  'results',
  'markers',
  'limitations',
];

type TextSlot =
  | 'description'
  | 'simple_summary'
  | 'technical_summary'
  | 'model_limit_summary';

const textSlots: { key: TextSlot; label: string }[] = [
  { key: 'description', label: 'Description' },
  { key: 'simple_summary', label: 'Simple summary' },
  { key: 'technical_summary', label: 'Technical summary' },
  { key: 'model_limit_summary', label: 'Model limit summary' },
];

const outcomeLabels: Record<(typeof OUTCOME_FIELDS)[number], string> = {
  label: 'Label',
  headline: 'Headline',
  headline_tooltip: 'Headline tooltip',
  card_tooltip: 'Card tooltip',
  outcome_summary: 'Outcome summary',
};

// A pipeline entry's wording. Its markers, alleles and rules come from the
// seed: change the seed and run again. Sections can be added, removed and
// moved, and every field can be linked to a source or a place in one.
function EntryEditor({ entry, onChange }: Props) {
  const ids = useId();
  // On a wide screen the short groups start open and the long ones (texts,
  // markers, limitations) folded; on a phone everything starts folded.
  const [open, setOpen] = useState<Record<GroupId, boolean>>(
    () =>
      Object.fromEntries(
        GROUPS.map((group) => [
          group,
          isWide() && (group === 'basics' || group === 'results'),
        ]),
      ) as Record<GroupId, boolean>,
  );
  // Keywords are typed as text, so the field keeps a comma being typed.
  const limitationKeys = useListKeys(entry.limitations.length);
  const [keywordsText, setKeywordsText] = useState(() =>
    entry.keywords.join(', '),
  );
  const links = useEntryLinks(entry, onChange);
  const findings = entry.evidence.findings.map((finding) => ({
    id: finding.id,
    name: links.nameOf(finding.id),
    url: links.urlOf(finding.id),
  }));
  const coverage = coverageOf(entry);
  const interpretation = entry.interpretation;
  const allOpen = GROUPS.every((group) => open[group]);

  function toggle(group: GroupId) {
    setOpen((current) => ({ ...current, [group]: !current[group] }));
  }

  function setText(key: TextSlot, value: string) {
    onChange((current) => ({
      ...current,
      texts: { ...current.texts, [key]: value },
    }));
  }

  function setOutcome(
    key: string,
    change: Partial<{
      label: string;
      headline: string;
      headline_tooltip: string;
      card_tooltip: string;
      outcome_summary: string;
      finding_ids: string[];
    }>,
  ) {
    onChange((current) => ({
      ...current,
      interpretation: {
        ...current.interpretation,
        outcomes: {
          ...current.interpretation.outcomes,
          [key]: { ...current.interpretation.outcomes[key], ...change },
        },
      },
    }));
  }

  function setMarker(
    index: number,
    change: Partial<{ summary: string; finding_ids: string[] }>,
  ) {
    onChange((current) => ({
      ...current,
      markers: current.markers.map((marker, position) =>
        position === index ? { ...marker, ...change } : marker,
      ),
    }));
  }

  function setMeaning(
    markerIndex: number,
    genotype: string,
    field: 'meaning' | 'effect',
    value: string,
  ) {
    onChange((current) => ({
      ...current,
      markers: current.markers.map((marker, position) =>
        position !== markerIndex
          ? marker
          : {
              ...marker,
              genotype_meanings: marker.genotype_meanings.map((meaning) =>
                meaning.genotype === genotype
                  ? { ...meaning, [field]: value }
                  : meaning,
              ),
            },
      ),
    }));
  }

  function reorderLimitations(order: number[]) {
    limitationKeys.reorder(order);
    onChange((current) => ({
      ...current,
      limitations: order.map((old) => current.limitations[old]),
      citations: reorderLinks(current.citations ?? {}, 'limitations', order),
    }));
  }

  return (
    <FieldLinksContext.Provider value={links.context}>
      <div className="@container grid min-w-0 gap-md">
        <div className="ui-panel flex flex-wrap items-center gap-sm p-md">
          <span className="ui-detail-note sm:flex-1">
            Linked: {coverage.linked} of {coverage.total} fields
          </span>
          <Button
            variant="secondary"
            onClick={() =>
              setOpen(
                Object.fromEntries(
                  GROUPS.map((group) => [group, !allOpen]),
                ) as Record<GroupId, boolean>,
              )
            }
          >
            {allOpen ? 'Fold all' : 'Expand all'}
          </Button>
        </div>

        <FoldGroup
          id="basics"
          reset={{
            ...groupReset(
              entry,
              onChange,
              ['name', 'keywords', 'evidence_level', 'evidence_rationale'],
              ['name', 'keywords', 'evidence_level', 'evidence_rationale'],
            ),
            apply: (
              saved: ReturnType<
                typeof groupReset<
                  TraitEntry,
                  'name' | 'keywords' | 'evidence_level' | 'evidence_rationale'
                >
              >['value'],
            ) => {
              setKeywordsText(saved.parts.keywords.join(', '));
              groupReset(
                entry,
                onChange,
                ['name', 'keywords', 'evidence_level', 'evidence_rationale'],
                ['name', 'keywords', 'evidence_level', 'evidence_rationale'],
              ).apply(saved);
            },
          }}
          title="Basics"
          summary="name, keywords, evidence level and why"
          open={open.basics}
          onToggle={() => toggle('basics')}
        >
          <Field
            label="Name"
            rows={1}
            path="name"
            value={entry.name}
            onChange={(name) => onChange((current) => ({ ...current, name }))}
          />
          <Field
            label="Keywords (comma-separated)"
            rows={1}
            path="keywords"
            value={keywordsText}
            onChange={(text) => {
              setKeywordsText(text);
              onChange((current) => ({
                ...current,
                keywords: text
                  .split(',')
                  .map((word) => word.trim())
                  .filter(Boolean),
              }));
            }}
          />
          <div className="ui-filter-label" data-path="evidence_level">
            <div className="flex items-center justify-between gap-2xs">
              <label htmlFor={`${ids}-level`}>Evidence level</label>
              <span className="flex items-center gap-3xs">
                <SavedReset
                  label="evidence level"
                  value={entry.evidence_level}
                  onReset={(value) =>
                    onChange((current) => ({
                      ...current,
                      evidence_level: value,
                    }))
                  }
                />
                <LinkButton path="evidence_level" label="Evidence level" />
              </span>
            </div>
            <Dropdown
              id={`${ids}-level`}
              value={entry.evidence_level}
              onChange={(value) =>
                onChange((current) => ({ ...current, evidence_level: value }))
              }
              options={evidenceLevels.map((level) => ({
                value: level,
                label: capitalize(level),
              }))}
            />
          </div>
          <Field
            label="Evidence note (why this level)"
            path="evidence_rationale"
            value={entry.evidence_rationale}
            onChange={(value) =>
              onChange((current) => ({
                ...current,
                evidence_rationale: value,
              }))
            }
          />
        </FoldGroup>

        <FoldGroup
          id="texts"
          reset={groupReset(entry, onChange, ['texts'], ['texts.'])}
          title="Texts"
          count={
            entry.texts.layers.simple.length +
            entry.texts.layers.genetic.length +
            entry.texts.layers.technical.length +
            entry.texts.practical_takeaway.length +
            entry.texts.research_spotlight.length
          }
          summary="description, summaries and the sections of every layer"
          open={open.texts}
          onToggle={() => toggle('texts')}
        >
          {textSlots.map((slot) => (
            <Field
              key={slot.key}
              label={slot.label}
              path={`texts.${slot.key}`}
              value={entry.texts[slot.key]}
              onChange={(value) => setText(slot.key, value)}
            />
          ))}
          <SectionsEditor
            entry={entry}
            onChange={onChange}
            findings={findings}
          />
        </FoldGroup>

        <FoldGroup
          id="results"
          reset={groupReset(
            entry,
            onChange,
            ['interpretation'],
            ['outcomes.', 'rules.'],
          )}
          title="Results"
          count={Object.keys(interpretation.outcomes).length}
          summary={
            interpretation.strategy === 'decision_table'
              ? `primary marker ${interpretation.primary_marker}`
              : 'educational: one result for everyone'
          }
          open={open.results}
          onToggle={() => toggle('results')}
        >
          {interpretation.strategy === 'decision_table' ? (
            <div className="grid gap-2xs" data-path="rules">
              <p className="ui-detail-note">
                Rules (from the seed), each with its 🔗:
              </p>
              <ul className="flex flex-wrap gap-sm">
                {interpretation.rules.map((rule) => (
                  <li
                    key={rule.genotype}
                    className="ui-pill flex items-center gap-2xs py-4xs text-xs"
                    data-path={`rules.${rule.genotype}`}
                  >
                    <span className="font-mono">
                      {rule.genotype} →{' '}
                      {interpretation.outcomes[rule.outcome]?.label ||
                        rule.outcome}
                    </span>
                    <LinkButton
                      path={`rules.${rule.genotype}`}
                      label={`rule for ${rule.genotype}`}
                    />
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="ui-detail-note">
              Educational entry: one result and no genotype rules.
            </p>
          )}
          {Object.entries(interpretation.outcomes).map(([key, outcome]) => (
            <div key={key} className="ui-panel-subtle grid min-w-0 gap-sm">
              <div className="flex items-start justify-between gap-sm">
                <p className="ui-item-title">{outcome.label || key}</p>
                <SavedReset
                  label={`result “${outcome.label || key}”`}
                  value={{
                    outcome,
                    links: linksUnder(entry.citations, [`outcomes.${key}.`]),
                  }}
                  onReset={(saved) =>
                    onChange((current) => ({
                      ...current,
                      interpretation: {
                        ...current.interpretation,
                        outcomes: {
                          ...current.interpretation.outcomes,
                          [key]: saved.outcome,
                        },
                      },
                      citations: withLinksUnder(
                        current.citations,
                        [`outcomes.${key}.`],
                        saved.links,
                      ),
                    }))
                  }
                />
              </div>
              {OUTCOME_FIELDS.map((field) => (
                <Field
                  key={field}
                  label={outcomeLabels[field]}
                  rows={
                    field === 'label' ? 1 : field === 'outcome_summary' ? 3 : 2
                  }
                  path={`outcomes.${key}.${field}`}
                  value={outcome[field]}
                  onChange={(value) => setOutcome(key, { [field]: value })}
                />
              ))}
              <GroupFindings
                label={`the result “${outcome.label || key}”`}
                ids={outcome.finding_ids ?? []}
                findings={findings}
                onChange={(finding_ids) => setOutcome(key, { finding_ids })}
              />
            </div>
          ))}
        </FoldGroup>

        <FoldGroup
          id="markers"
          reset={groupReset(entry, onChange, ['markers'], ['markers.'])}
          title="Markers"
          count={entry.markers.length}
          summary="marker summaries and genotype wording"
          open={open.markers}
          onToggle={() => toggle('markers')}
        >
          {entry.markers.map((marker, markerIndex) => {
            const where = `markers.${marker.rsid}`;
            return (
              <div
                key={marker.rsid}
                className="ui-panel-subtle grid min-w-0 gap-sm"
              >
                <div>
                  <div className="flex items-start justify-between gap-sm">
                    <p className="ui-item-title">
                      {marker.rsid} · {marker.gene}
                    </p>
                    <SavedReset
                      label={`marker ${marker.rsid}`}
                      value={{
                        marker,
                        links: linksUnder(entry.citations, [`${where}.`]),
                      }}
                      onReset={(saved) =>
                        onChange((current) => ({
                          ...current,
                          markers: current.markers.map((item) =>
                            item.rsid === marker.rsid ? saved.marker : item,
                          ),
                          citations: withLinksUnder(
                            current.citations,
                            [`${where}.`],
                            saved.links,
                          ),
                        }))
                      }
                    />
                  </div>
                  <p className="ui-detail-note wrap-anywhere">
                    Alleles {marker.alleles.join('/')}
                    {marker.placements.map(
                      (placement) =>
                        ` · ${placement.genome_build} chr${placement.chromosome}:${placement.position}`,
                    )}
                  </p>
                </div>
                <Field
                  label="Marker summary"
                  path={`${where}.summary`}
                  value={marker.summary}
                  onChange={(summary) => setMarker(markerIndex, { summary })}
                />
                {marker.genotype_meanings.map((meaning) => (
                  <div
                    key={meaning.genotype}
                    className="grid min-w-0 gap-sm rounded-sm border border-border p-sm @xl:grid-cols-[5rem_minmax(0,1fr)_minmax(0,1fr)]"
                  >
                    <div>
                      <p className="ui-item-title font-mono">
                        {meaning.genotype}
                      </p>
                      {meaning.outcome ? (
                        <p className="ui-detail-note">→ {meaning.outcome}</p>
                      ) : null}
                    </div>
                    <Field
                      label="Meaning"
                      rows={2}
                      path={`${where}.genotypes.${meaning.genotype}.meaning`}
                      value={meaning.meaning}
                      onChange={(value) =>
                        setMeaning(
                          markerIndex,
                          meaning.genotype,
                          'meaning',
                          value,
                        )
                      }
                    />
                    <Field
                      label="Effect"
                      rows={2}
                      path={`${where}.genotypes.${meaning.genotype}.effect`}
                      value={meaning.effect}
                      onChange={(value) =>
                        setMeaning(
                          markerIndex,
                          meaning.genotype,
                          'effect',
                          value,
                        )
                      }
                    />
                  </div>
                ))}
                <GroupFindings
                  label={`the marker ${marker.rsid}`}
                  ids={marker.finding_ids}
                  findings={findings}
                  required
                  onChange={(finding_ids) =>
                    setMarker(markerIndex, { finding_ids })
                  }
                />
              </div>
            );
          })}
        </FoldGroup>

        <FoldGroup
          id="limitations"
          reset={groupReset(entry, onChange, ['limitations'], ['limitations['])}
          title="Limitations"
          count={entry.limitations.length}
          open={open.limitations}
          onToggle={() => toggle('limitations')}
          actions={
            <Button
              variant="secondary"
              onClick={() =>
                onChange((current) => ({
                  ...current,
                  limitations: [...current.limitations, ''],
                }))
              }
            >
              + Add limitation
            </Button>
          }
        >
          {entry.limitations.map((limitation, index) => (
            <div
              key={limitationKeys.keys[index]}
              className="flex min-w-0 items-start gap-sm"
            >
              <Field
                className="flex-1"
                label={`Limitation ${index + 1}`}
                rows={2}
                path={`limitations[${index}]`}
                value={limitation}
                onChange={(value) =>
                  onChange((current) => ({
                    ...current,
                    limitations: current.limitations.map((item, position) =>
                      position === index ? value : item,
                    ),
                  }))
                }
              />
              <ItemTools
                index={index}
                count={entry.limitations.length}
                name={`limitation ${index + 1}`}
                canRemove={entry.limitations.length > 1}
                confirm={
                  limitation.trim()
                    ? `Remove limitation ${index + 1}?`
                    : undefined
                }
                onMove={(from, to) =>
                  reorderLimitations(
                    movedOrder(entry.limitations.length, from, to),
                  )
                }
                onRemove={(at) =>
                  reorderLimitations(
                    entry.limitations
                      .map((_, position) => position)
                      .filter((position) => position !== at),
                  )
                }
              />
            </div>
          ))}
        </FoldGroup>
      </div>
      {links.popup}
    </FieldLinksContext.Provider>
  );
}

export default EntryEditor;
