import { type FormEvent, useId, useState } from 'react';

import type { EntryUpdate } from '../../hooks/useCuratorEntry';
import type { EntrySection, EvidenceLevel, TraitEntry } from '../../types/api';
import Button from '../Button';

// The run sets the level from a GWAS hit or the papers; the curator may
// correct it before approving.
const evidenceLevels: EvidenceLevel[] = ['strong', 'moderate', 'limited'];

type Props = {
  entry: TraitEntry;
  isDirty: boolean;
  isSaving: boolean;
  saveErrors: string[];
  onChange: (update: EntryUpdate) => void;
  onSave: () => void;
};

type TextSlot =
  | 'description'
  | 'simple_summary'
  | 'technical_summary'
  | 'model_limit_summary';
type LayerGroup = keyof TraitEntry['texts']['layers'];
type SectionGroup = LayerGroup | 'practical_takeaway' | 'research_spotlight';
type OutcomeSlot =
  | 'label'
  | 'headline'
  | 'headline_tooltip'
  | 'card_tooltip'
  | 'outcome_summary';
type MeaningSlot = 'meaning' | 'effect';

const textSlots: { key: TextSlot; label: string }[] = [
  { key: 'description', label: 'Description' },
  { key: 'simple_summary', label: 'Simple summary' },
  { key: 'technical_summary', label: 'Technical summary' },
  { key: 'model_limit_summary', label: 'Model limit summary' },
];

const sectionGroups: { key: SectionGroup; label: string }[] = [
  { key: 'simple', label: 'Simple layer' },
  { key: 'genetic', label: 'Genetic layer' },
  { key: 'technical', label: 'Technical layer' },
  { key: 'practical_takeaway', label: 'Practical takeaway' },
  { key: 'research_spotlight', label: 'Research spotlight' },
];

const outcomeSlots: { key: OutcomeSlot; label: string; rows: number }[] = [
  { key: 'label', label: 'Label', rows: 1 },
  { key: 'headline', label: 'Headline', rows: 2 },
  { key: 'headline_tooltip', label: 'Headline tooltip', rows: 2 },
  { key: 'card_tooltip', label: 'Card tooltip', rows: 2 },
  { key: 'outcome_summary', label: 'Outcome summary', rows: 3 },
];

function isLayer(group: SectionGroup): group is LayerGroup {
  return group === 'simple' || group === 'genetic' || group === 'technical';
}

function sectionsOf(entry: TraitEntry, group: SectionGroup): EntrySection[] {
  return isLayer(group) ? entry.texts.layers[group] : entry.texts[group];
}

function withSections(
  entry: TraitEntry,
  group: SectionGroup,
  sections: EntrySection[],
): TraitEntry {
  if (isLayer(group)) {
    return {
      ...entry,
      texts: {
        ...entry.texts,
        layers: { ...entry.texts.layers, [group]: sections },
      },
    };
  }

  return { ...entry, texts: { ...entry.texts, [group]: sections } };
}

function splitList(text: string, separator: string) {
  return text
    .split(separator)
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
}

function citesNote(findingIds: string[] | undefined) {
  return findingIds && findingIds.length > 0
    ? `cites ${findingIds.join(', ')}`
    : '';
}

function TextField({
  label,
  value,
  rows = 3,
  onChange,
}: {
  label: string;
  value: string;
  rows?: number;
  onChange: (value: string) => void;
}) {
  const id = useId();

  return (
    <div className="ui-filter-label">
      <label htmlFor={id}>{label}</label>
      <textarea
        id={id}
        className="ui-search-input resize-y font-normal leading-regular"
        rows={rows}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  );
}

function EntryEditor({
  entry,
  isDirty,
  isSaving,
  saveErrors,
  onChange,
  onSave,
}: Props) {
  // Keywords and limitations are typed as text and parsed into lists, so the
  // field keeps a separator the curator is still typing after.
  const [keywordsText, setKeywordsText] = useState(() =>
    entry.keywords.join(', '),
  );
  const [limitationsText, setLimitationsText] = useState(() =>
    entry.limitations.join('\n'),
  );
  const interpretation = entry.interpretation;

  function setText(key: TextSlot, value: string) {
    onChange((current) => ({
      ...current,
      texts: { ...current.texts, [key]: value },
    }));
  }

  function setSection(
    group: SectionGroup,
    index: number,
    field: 'title' | 'body',
    value: string,
  ) {
    onChange((current) =>
      withSections(
        current,
        group,
        sectionsOf(current, group).map((section, position) =>
          position === index ? { ...section, [field]: value } : section,
        ),
      ),
    );
  }

  function setOutcome(key: string, field: OutcomeSlot, value: string) {
    onChange((current) => ({
      ...current,
      interpretation: {
        ...current.interpretation,
        outcomes: {
          ...current.interpretation.outcomes,
          [key]: { ...current.interpretation.outcomes[key], [field]: value },
        },
      },
    }));
  }

  function setMarkerSummary(index: number, value: string) {
    onChange((current) => ({
      ...current,
      markers: current.markers.map((marker, position) =>
        position === index ? { ...marker, summary: value } : marker,
      ),
    }));
  }

  function setMeaning(
    markerIndex: number,
    meaningIndex: number,
    field: MeaningSlot,
    value: string,
  ) {
    onChange((current) => ({
      ...current,
      markers: current.markers.map((marker, position) =>
        position !== markerIndex
          ? marker
          : {
              ...marker,
              genotype_meanings: marker.genotype_meanings.map(
                (meaning, meaningPosition) =>
                  meaningPosition === meaningIndex
                    ? { ...meaning, [field]: value }
                    : meaning,
              ),
            },
      ),
    }));
  }

  function handleKeywords(text: string) {
    setKeywordsText(text);
    onChange((current) => ({ ...current, keywords: splitList(text, ',') }));
  }

  function handleLimitations(text: string) {
    setLimitationsText(text);
    onChange((current) => ({
      ...current,
      limitations: splitList(text, '\n'),
    }));
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isDirty && !isSaving) {
      onSave();
    }
  }

  return (
    <form onSubmit={handleSubmit}>
      {/* Disabled while saving: the saved answer replaces the draft, so text
          typed in the meantime would be lost. */}
      <fieldset
        className="grid min-w-0 gap-xl"
        disabled={isSaving}
        aria-busy={isSaving}
      >
        <div className="ui-panel">
          <div className="flex flex-wrap items-start justify-between gap-sm">
            <div>
              <p className="ui-eyebrow">edit</p>
              <h2 className="ui-section-title">Wording</h2>
              <p className="ui-item-body">
                Only the wording and the evidence level are editable here. The
                name, category, genes, alleles, placements, rules, sources,
                findings and each section&apos;s cited finding ids are shown for
                reference and stay as they are; change those in the JSON file.
              </p>
            </div>
            <div className="flex items-center gap-sm">
              <span className="ui-detail-note" role="status">
                {isSaving
                  ? 'Saving...'
                  : isDirty
                    ? 'Unsaved edits'
                    : 'No unsaved edits'}
              </span>
              <Button type="submit" disabled={!isDirty || isSaving}>
                {isSaving ? 'Saving...' : 'Save'}
              </Button>
            </div>
          </div>

          {saveErrors.length > 0 ? (
            <div className="ui-panel-error mt-md" role="alert">
              <p className="font-semibold">The entry was not saved.</p>
              <ul className="mt-2xs grid gap-4xs">
                {saveErrors.map((problem, index) => (
                  <li key={`${index}-${problem}`}>{problem}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="mt-lg grid gap-md">
            <TextField
              label="Keywords (comma-separated)"
              rows={2}
              value={keywordsText}
              onChange={handleKeywords}
            />
            <label className="ui-filter-label">
              <span>Evidence level</span>
              <select
                className="ui-search-input font-normal"
                value={entry.evidence_level}
                onChange={(event) =>
                  onChange((current) => ({
                    ...current,
                    evidence_level: event.target.value as EvidenceLevel,
                  }))
                }
              >
                {evidenceLevels.map((level) => (
                  <option key={level} value={level}>
                    {level}
                  </option>
                ))}
              </select>
            </label>
            <TextField
              label="Evidence note (why this level)"
              value={entry.evidence_rationale}
              onChange={(value) =>
                onChange((current) => ({
                  ...current,
                  evidence_rationale: value,
                }))
              }
            />
            {textSlots.map((slot) => (
              <TextField
                key={slot.key}
                label={slot.label}
                value={entry.texts[slot.key]}
                onChange={(value) => setText(slot.key, value)}
              />
            ))}
          </div>
        </div>

        {sectionGroups.map((group) => (
          <div key={group.key} className="ui-panel">
            <p className="ui-eyebrow">sections</p>
            <h2 className="ui-section-title">{group.label}</h2>
            <div className="mt-lg grid gap-md">
              {sectionsOf(entry, group.key).map((section, index) => (
                <div key={index} className="ui-panel-subtle grid gap-sm">
                  <TextField
                    label={`Section ${index + 1} title`}
                    rows={1}
                    value={section.title}
                    onChange={(value) =>
                      setSection(group.key, index, 'title', value)
                    }
                  />
                  <TextField
                    label="Body"
                    rows={4}
                    value={section.body}
                    onChange={(value) =>
                      setSection(group.key, index, 'body', value)
                    }
                  />
                  {citesNote(section.finding_ids) ? (
                    <p className="ui-detail-note">
                      {citesNote(section.finding_ids)}
                    </p>
                  ) : null}
                </div>
              ))}
            </div>
          </div>
        ))}

        <div className="ui-panel">
          <p className="ui-eyebrow">
            interpretation · {interpretation.strategy.replace('_', ' ')}
          </p>
          <h2 className="ui-section-title">Outcomes</h2>
          <p className="ui-item-body">
            {interpretation.strategy === 'decision_table'
              ? `Primary marker ${interpretation.primary_marker}. Rules: ${interpretation.rules
                  .map((rule) => `${rule.genotype} -> ${rule.outcome}`)
                  .join(', ')}.`
              : 'Educational entry: one outcome and no genotype rules.'}
          </p>
          <div className="mt-lg grid gap-md">
            {Object.entries(interpretation.outcomes).map(([key, outcome]) => (
              <div key={key} className="ui-panel-subtle grid gap-sm">
                <p className="ui-item-title">
                  {key}{' '}
                  <span className="ui-detail-note">
                    ({outcome.tone}
                    {citesNote(outcome.finding_ids)
                      ? `, ${citesNote(outcome.finding_ids)}`
                      : ''}
                    )
                  </span>
                </p>
                {outcomeSlots.map((slot) => (
                  <TextField
                    key={slot.key}
                    label={slot.label}
                    rows={slot.rows}
                    value={outcome[slot.key]}
                    onChange={(value) => setOutcome(key, slot.key, value)}
                  />
                ))}
              </div>
            ))}
          </div>
        </div>

        <div className="ui-panel">
          <p className="ui-eyebrow">markers</p>
          <h2 className="ui-section-title">Genotype wording</h2>
          <div className="mt-lg grid gap-md">
            {entry.markers.map((marker, markerIndex) => (
              <div key={marker.rsid} className="ui-panel-subtle grid gap-sm">
                <div>
                  <p className="ui-item-title">
                    {marker.rsid} · {marker.gene}
                  </p>
                  <p className="ui-detail-note">
                    Alleles {marker.alleles.join('/')}
                    {marker.placements.map(
                      (placement) =>
                        ` · ${placement.genome_build} chr${placement.chromosome}:${placement.position}`,
                    )}
                    {citesNote(marker.finding_ids)
                      ? ` · ${citesNote(marker.finding_ids)}`
                      : ''}
                  </p>
                </div>
                <TextField
                  label="Marker summary"
                  value={marker.summary}
                  onChange={(value) => setMarkerSummary(markerIndex, value)}
                />
                {marker.genotype_meanings.map((meaning, meaningIndex) => (
                  <div
                    key={meaning.genotype}
                    className="grid gap-sm rounded-sm border border-border p-md md:grid-cols-[6rem_minmax(0,1fr)_minmax(0,12rem)]"
                  >
                    <div>
                      <p className="ui-item-title font-mono">
                        {meaning.genotype}
                      </p>
                      {meaning.outcome ? (
                        <p className="ui-detail-note">
                          -&gt; {meaning.outcome}
                        </p>
                      ) : null}
                    </div>
                    <TextField
                      label="Meaning"
                      rows={2}
                      value={meaning.meaning}
                      onChange={(value) =>
                        setMeaning(markerIndex, meaningIndex, 'meaning', value)
                      }
                    />
                    <TextField
                      label="Effect"
                      rows={2}
                      value={meaning.effect}
                      onChange={(value) =>
                        setMeaning(markerIndex, meaningIndex, 'effect', value)
                      }
                    />
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>

        <div className="ui-panel">
          <p className="ui-eyebrow">limits</p>
          <h2 className="ui-section-title">Limitations</h2>
          <div className="mt-lg">
            <TextField
              label="One limitation per line"
              rows={Math.max(4, entry.limitations.length + 1)}
              value={limitationsText}
              onChange={handleLimitations}
            />
          </div>
        </div>

        <div className="ui-panel">
          <p className="ui-eyebrow">read-only</p>
          <h2 className="ui-section-title">Sources and findings</h2>
          <p className="ui-item-body">
            Evidence is not edited here; the Evidence tab shows it in full.
          </p>
          <ul className="mt-lg grid gap-2xs">
            {entry.evidence.sources.map((source) => (
              <li
                key={source.id}
                className="text-sm leading-regular text-content-subtle"
              >
                <span className="font-mono text-xs text-content-faint">
                  {source.id}
                </span>{' '}
                {source.name} · {source.reference}
              </li>
            ))}
          </ul>
          <ul className="mt-md grid gap-2xs">
            {entry.evidence.findings.map((finding) => (
              <li
                key={finding.id}
                className="text-sm leading-regular text-content-subtle"
              >
                <span className="font-mono text-xs text-content-faint">
                  {finding.id}
                </span>{' '}
                {finding.support} · {finding.statement}
              </li>
            ))}
          </ul>
        </div>
      </fieldset>
    </form>
  );
}

export default EntryEditor;
