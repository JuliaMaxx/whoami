import { useId, useState } from 'react';

import { useConfirm } from '../../context/ConfirmContext';
import { FieldLinksContext } from '../../context/FieldLinksContext';
import useEntryLinks from '../../hooks/useEntryLinks';
import type {
  DraftFinding,
  DraftSource,
  EvidenceLevel,
  MissingItem,
  TraitCategory,
} from '../../types/api';
import { useListKeys } from '../../hooks/useEditorReset';
import {
  coverageOf,
  fieldGroups,
  groupReset,
  keepExistingLinks,
  movedOrder,
  reorderLinks,
} from '../../utils/entryFields';
import {
  type ManualDraft,
  emptyFinding,
  emptySource,
  settle,
} from '../../utils/manualDraft';
import { capitalize } from '../../utils/formatLabels';
import { isWide } from '../../utils/screen';
import Button from '../Button';
import Dropdown from '../Dropdown';
import {
  Field,
  FoldGroup,
  ItemTools,
  LinkButton,
  SavedReset,
} from './EditorParts';
import { MarkersEditor, ResultsEditor } from './ManualMarkers';
import SectionsEditor from './SectionsEditor';

type Update = (update: (current: ManualDraft) => ManualDraft) => void;

export type FirstPass = {
  // Why it cannot be taken now ('' when it can).
  blocked: string;
  // Taken already: it is taken once, so the button is off for good.
  taken: boolean;
  isTaking: boolean;
  message: string;
  onTake: () => void;
};

type Props = {
  draft: ManualDraft;
  onChange: Update;
  // What the draft still lacks (follows unsaved edits).
  missing: MissingItem[];
  // Null for a catalog entry: its first pass was taken while it was a draft.
  firstPass: FirstPass | null;
};

type GroupId =
  | 'basics'
  | 'sources'
  | 'markers'
  | 'results'
  | 'texts'
  | 'limitations'
  | 'findings';

const GROUPS: GroupId[] = [
  'basics',
  'texts',
  'results',
  'markers',
  'limitations',
  'sources',
  'findings',
];

const categories: TraitCategory[] = [
  'health',
  'nutrition',
  'appearance',
  'behavior',
];
const levels: EvidenceLevel[] = ['strong', 'moderate', 'limited'];
const supports: DraftFinding['support'][] = [
  'context',
  'supports',
  'contradicts',
];

// The group a field path belongs to, to open it before jumping there.
function groupOf(path: string): GroupId {
  if (path.startsWith('evidence.sources')) return 'sources';
  if (path.startsWith('evidence.findings')) return 'findings';
  if (path.startsWith('markers')) return 'markers';
  if (
    path.startsWith('outcomes') ||
    path.startsWith('rules') ||
    path.startsWith('interpretation')
  ) {
    return 'results';
  }
  if (path.startsWith('texts')) return 'texts';
  if (path.startsWith('limitations')) return 'limitations';
  return 'basics';
}

// Every part of a manual entry, typed by the curator: nothing is filled in
// from dbSNP or anywhere else. Each field has its 🔗 to link it to a whole
// source or a place in a source.
function ManualEditor({ draft, onChange, missing, firstPass }: Props) {
  const ids = useId();
  const ask = useConfirm();
  // Folded by default on a phone, open on a wider screen.
  const [open, setOpen] = useState<Record<GroupId, boolean>>(
    () =>
      Object.fromEntries(GROUPS.map((group) => [group, isWide()])) as Record<
        GroupId,
        boolean
      >,
  );
  const limitationKeys = useListKeys(draft.limitations.length);
  const [keywordsText, setKeywordsText] = useState(() =>
    draft.keywords.join(', '),
  );
  const [showMissing, setShowMissing] = useState(false);

  // Opens the field's group and brings the field into view.
  function jump(path: string) {
    setOpen((current) => ({ ...current, [groupOf(path)]: true }));
    window.requestAnimationFrame(() => {
      // The field itself, else the closest part that holds it
      // ("markers.rs12" for "markers.rs12.placements", never "markers.rs1").
      const holds = (part: string) =>
        path === part ||
        path.startsWith(`${part}.`) ||
        path.startsWith(`${part}[`);
      const target =
        Array.from(document.querySelectorAll<HTMLElement>('[data-path]'))
          .filter((element) => holds(element.dataset.path ?? '\u0000'))
          .sort(
            (a, b) =>
              (b.dataset.path ?? '').length - (a.dataset.path ?? '').length,
          )[0] ??
        document.querySelector<HTMLElement>(`[data-group="${groupOf(path)}"]`);
      // A folded group of sections (a <details>) opens first.
      for (
        let fold = target?.closest('details') ?? null;
        fold;
        fold = fold.parentElement?.closest('details') ?? null
      ) {
        fold.open = true;
      }
      target?.scrollIntoView({ block: 'center', behavior: 'smooth' });
      // The field to type in, else the first button (e.g. "+ Add section").
      (
        target?.querySelector<HTMLElement>(
          'input, textarea, button[role=combobox]',
        ) ?? target?.querySelector<HTMLElement>('button')
      )?.focus({ preventScroll: true });
    });
  }

  const links = useEntryLinks(draft, onChange, () => jump('evidence.sources'));
  const coverage = coverageOf(draft);
  const findingNames = draft.evidence.findings.map((finding) => ({
    id: finding.id,
    name: links.nameOf(finding.id),
    url: links.urlOf(finding.id),
  }));
  const allOpen = GROUPS.every((group) => open[group]);

  function toggle(group: GroupId) {
    setOpen((current) => ({ ...current, [group]: !current[group] }));
  }

  function set<K extends keyof ManualDraft>(key: K, value: ManualDraft[K]) {
    onChange((current) => ({ ...current, [key]: value }));
  }

  function setText(
    key:
      | 'description'
      | 'simple_summary'
      | 'technical_summary'
      | 'model_limit_summary',
    value: string,
  ) {
    onChange((current) => ({
      ...current,
      texts: { ...current.texts, [key]: value },
    }));
  }

  function setSource(index: number, change: Partial<DraftSource>) {
    onChange((current) => ({
      ...current,
      evidence: {
        ...current.evidence,
        sources: current.evidence.sources.map((source, position) =>
          position === index ? { ...source, ...change } : source,
        ),
      },
    }));
  }

  function usesOf(id: string) {
    const linked =
      Object.values(draft.citations).some((list) => list.includes(id)) ||
      fieldGroups(draft).some(([, findings]) => findings.includes(id));
    const cited = draft.evidence.findings.some(
      (finding) => finding.source_id === id,
    );
    return linked || cited;
  }

  async function removeEvidence(kind: 'sources' | 'findings', id: string) {
    if (
      usesOf(id) &&
      !(await ask({
        title: `Remove ${id}?`,
        message: 'It is linked or used: every link to it goes too.',
        confirmLabel: 'Remove',
        danger: true,
      }))
    ) {
      return;
    }
    onChange((current) => {
      // A source takes its findings with it, and every link to them.
      const gone = new Set([
        id,
        ...current.evidence.findings
          .filter((item) => kind === 'sources' && item.source_id === id)
          .map((item) => item.id),
      ]);
      const drop = (list: string[]) => list.filter((item) => !gone.has(item));
      const citations = Object.fromEntries(
        Object.entries(current.citations).map(([path, list]) => [
          path,
          drop(list),
        ]),
      );
      const sections = (list: ManualDraft['texts']['practical_takeaway']) =>
        list.map((section) => ({
          ...section,
          finding_ids: drop(section.finding_ids),
        }));
      const texts = current.texts;
      return keepExistingLinks({
        ...current,
        citations,
        texts: {
          ...texts,
          layers: {
            simple: sections(texts.layers.simple),
            genetic: sections(texts.layers.genetic),
            technical: sections(texts.layers.technical),
          },
          practical_takeaway: sections(texts.practical_takeaway),
          research_spotlight: sections(texts.research_spotlight),
        },
        markers: current.markers.map((marker) => ({
          ...marker,
          finding_ids: drop(marker.finding_ids),
        })),
        interpretation: {
          ...current.interpretation,
          outcomes: Object.fromEntries(
            Object.entries(current.interpretation.outcomes).map(
              ([key, outcome]) => [
                key,
                { ...outcome, finding_ids: drop(outcome.finding_ids) },
              ],
            ),
          ),
        },
        evidence: {
          sources:
            kind === 'sources'
              ? current.evidence.sources.filter((item) => item.id !== id)
              : current.evidence.sources,
          findings: current.evidence.findings.filter(
            (item) => !gone.has(item.id),
          ),
        },
      });
    });
  }

  function setFinding(index: number, change: Partial<DraftFinding>) {
    onChange((current) => ({
      ...current,
      evidence: {
        ...current.evidence,
        findings: current.evidence.findings.map((finding, position) =>
          position === index ? { ...finding, ...change } : finding,
        ),
      },
    }));
  }

  function reorderLimitations(order: number[]) {
    limitationKeys.reorder(order);
    onChange((current) => ({
      ...current,
      limitations: order.map((old) => current.limitations[old]),
      citations: reorderLinks(current.citations, 'limitations', order),
    }));
  }

  const strategy = draft.interpretation.strategy;

  return (
    <FieldLinksContext.Provider value={links.context}>
      <div className="@container grid min-w-0 gap-md">
        <div className="ui-panel flex flex-wrap items-center gap-sm p-md">
          {missing.length > 0 ? (
            <button
              type="button"
              className="ui-result-badge ui-badge-warning"
              aria-expanded={showMissing}
              onClick={() => setShowMissing((shown) => !shown)}
            >
              <span
                aria-hidden="true"
                className={`ui-transition ${showMissing ? 'rotate-90' : ''}`}
              >
                ▸
              </span>
              {missing.length} thing{missing.length === 1 ? '' : 's'} missing
            </button>
          ) : (
            <span className="ui-result-badge ui-badge-success">
              Nothing missing
            </span>
          )}
          <span className="ui-detail-note">
            Linked: {coverage.linked} of {coverage.total} fields
          </span>
          <Button
            variant="secondary"
            className="ml-auto"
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
          {showMissing && missing.length > 0 ? (
            <ul className="grid w-full gap-4xs md:ui-scroll-area md:max-h-60">
              {missing.map((item, index) => (
                <li key={`${index}-${item.path}`}>
                  <button
                    type="button"
                    className="ui-link text-left text-sm wrap-anywhere"
                    onClick={() => jump(item.path)}
                  >
                    {item.message}
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </div>

        <FoldGroup
          id="basics"
          reset={{
            value: groupReset(
              draft,
              onChange,
              [
                'name',
                'category',
                'keywords',
                'evidence_level',
                'evidence_rationale',
              ],
              ['name', 'keywords', 'evidence_level', 'evidence_rationale'],
            ).value,
            apply: (
              saved: ReturnType<
                typeof groupReset<
                  ManualDraft,
                  | 'name'
                  | 'category'
                  | 'keywords'
                  | 'evidence_level'
                  | 'evidence_rationale'
                >
              >['value'],
            ) => {
              setKeywordsText(saved.parts.keywords.join(', '));
              groupReset(
                draft,
                onChange,
                [
                  'name',
                  'category',
                  'keywords',
                  'evidence_level',
                  'evidence_rationale',
                ],
                ['name', 'keywords', 'evidence_level', 'evidence_rationale'],
              ).apply(saved);
            },
          }}
          title="Basics"
          summary="name, category, keywords, evidence level and why"
          open={open.basics}
          onToggle={() => toggle('basics')}
        >
          <div className="grid gap-sm @md:grid-cols-2 @md:items-end">
            <Field
              label="Name"
              rows={1}
              path="name"
              value={draft.name}
              onChange={(value) => set('name', value)}
            />
            <div className="ui-filter-label">
              <span className="flex items-center justify-between gap-2xs">
                <label htmlFor={`${ids}-category`}>Category</label>
                <SavedReset
                  label="category"
                  value={draft.category}
                  onReset={(value) =>
                    onChange((current) => ({ ...current, category: value }))
                  }
                />
              </span>
              <Dropdown
                id={`${ids}-category`}
                value={draft.category}
                onChange={(value) => set('category', value)}
                options={categories.map((value) => ({
                  value,
                  label: capitalize(value),
                }))}
              />
            </div>
          </div>
          <Field
            label="Keywords (comma-separated)"
            rows={1}
            path="keywords"
            value={keywordsText}
            onChange={(text) => {
              setKeywordsText(text);
              set(
                'keywords',
                text
                  .split(',')
                  .map((word) => word.trim())
                  .filter(Boolean),
              );
            }}
          />
          <div className="ui-filter-label" data-path="evidence_level">
            <div className="flex items-center justify-between gap-2xs">
              <label htmlFor={`${ids}-level`}>Evidence level</label>
              <span className="flex items-center gap-3xs">
                <SavedReset
                  label="evidence level"
                  value={draft.evidence_level}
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
              value={draft.evidence_level ?? ''}
              placeholder="not chosen yet"
              onChange={(value) =>
                set('evidence_level', value === '' ? null : value)
              }
              options={[
                { value: '' as const, label: 'not chosen yet' },
                ...levels.map((value) => ({
                  value,
                  label: capitalize(value),
                })),
              ]}
            />
          </div>
          <Field
            label="Why this evidence level"
            path="evidence_rationale"
            value={draft.evidence_rationale}
            onChange={(value) => set('evidence_rationale', value)}
          />
        </FoldGroup>

        <FoldGroup
          id="texts"
          reset={groupReset(draft, onChange, ['texts'], ['texts.'])}
          title="Texts"
          summary="description, summaries, Simple / Genetic / Technical / Practical / Spotlight sections"
          open={open.texts}
          onToggle={() => toggle('texts')}
        >
          <Field
            label="Description"
            path="texts.description"
            value={draft.texts.description}
            onChange={(value) => setText('description', value)}
          />
          <Field
            label="Simple summary"
            path="texts.simple_summary"
            value={draft.texts.simple_summary}
            onChange={(value) => setText('simple_summary', value)}
          />
          <Field
            label="Technical summary"
            path="texts.technical_summary"
            value={draft.texts.technical_summary}
            onChange={(value) => setText('technical_summary', value)}
          />
          <Field
            label="Model limit summary"
            path="texts.model_limit_summary"
            value={draft.texts.model_limit_summary}
            onChange={(value) => setText('model_limit_summary', value)}
          />
          <SectionsEditor
            entry={draft}
            onChange={onChange}
            findings={findingNames}
          />
        </FoldGroup>

        <FoldGroup
          id="results"
          reset={groupReset(
            draft,
            onChange,
            ['interpretation'],
            ['outcomes.', 'rules.'],
            settle,
          )}
          title="Results"
          count={Object.keys(draft.interpretation.outcomes).length}
          summary={
            strategy === 'educational'
              ? 'educational only: one result for everyone'
              : 'the results you add and the “couldn’t read your DNA” result'
          }
          open={open.results}
          onToggle={() => toggle('results')}
        >
          <ResultsEditor
            draft={draft}
            onChange={onChange}
            findings={findingNames}
          />
        </FoldGroup>

        <FoldGroup
          id="markers"
          reset={groupReset(draft, onChange, ['markers'], ['markers.'], settle)}
          title="Markers"
          count={draft.markers.length}
          summary="rsID, gene, alleles, positions and the genotype rows"
          open={open.markers}
          onToggle={() => toggle('markers')}
        >
          <MarkersEditor
            draft={draft}
            onChange={onChange}
            findings={findingNames}
          />
        </FoldGroup>

        <FoldGroup
          id="limitations"
          reset={groupReset(draft, onChange, ['limitations'], ['limitations['])}
          title="Limitations"
          count={draft.limitations.length}
          open={open.limitations}
          onToggle={() => toggle('limitations')}
          actions={
            <Button
              variant="secondary"
              onClick={() => set('limitations', [...draft.limitations, ''])}
            >
              + Add limitation
            </Button>
          }
        >
          <div className="grid gap-sm" data-path="limitations">
            {draft.limitations.length === 0 ? (
              <p className="ui-detail-note">No limitation yet.</p>
            ) : null}
            {draft.limitations.map((limitation, index) => (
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
                    set(
                      'limitations',
                      draft.limitations.map((item, position) =>
                        position === index ? value : item,
                      ),
                    )
                  }
                />
                <ItemTools
                  index={index}
                  count={draft.limitations.length}
                  name={`limitation ${index + 1}`}
                  confirm={
                    limitation.trim()
                      ? `Remove limitation ${index + 1}?`
                      : undefined
                  }
                  onMove={(from, to) =>
                    reorderLimitations(
                      movedOrder(draft.limitations.length, from, to),
                    )
                  }
                  onRemove={(at) =>
                    reorderLimitations(
                      draft.limitations
                        .map((_, position) => position)
                        .filter((position) => position !== at),
                    )
                  }
                />
              </div>
            ))}
          </div>
        </FoldGroup>

        <div className="mt-sm border-t border-border pt-md">
          <p className="ui-eyebrow">evidence</p>
          <p className="ui-detail-note">
            The sources and the places in them that the fields above link to.
          </p>
        </div>

        <FoldGroup
          id="sources"
          reset={{
            value: draft.evidence.sources,
            apply: (saved: ManualDraft['evidence']['sources']) =>
              onChange((current) => ({
                ...current,
                evidence: { ...current.evidence, sources: saved },
              })),
          }}
          title="Sources"
          count={draft.evidence.sources.length}
          summary={
            draft.evidence.sources
              .map((source) => `${source.id} ${source.name}`)
              .join(' · ') || 'papers and pages you read'
          }
          open={open.sources}
          onToggle={() => toggle('sources')}
          actions={
            <Button
              variant="secondary"
              onClick={() =>
                onChange((current) => ({
                  ...current,
                  evidence: {
                    ...current.evidence,
                    sources: [
                      ...current.evidence.sources,
                      emptySource(current),
                    ],
                  },
                }))
              }
            >
              + Add source
            </Button>
          }
        >
          {draft.evidence.sources.length === 0 ? (
            <p className="ui-detail-note" data-path="evidence.sources">
              No source yet. Add the papers and pages you read; then link fields
              to them.
            </p>
          ) : null}
          {draft.evidence.sources.map((source, index) => {
            const where = `evidence.sources.${source.id}`;
            return (
              <div
                key={source.id}
                className="ui-panel-subtle grid min-w-0 gap-sm"
                data-path={where}
              >
                <div className="flex items-center justify-between gap-sm">
                  <p className="ui-item-title">{source.id}</p>
                  <Button
                    variant="secondary"
                    onClick={() => void removeEvidence('sources', source.id)}
                  >
                    Remove
                  </Button>
                </div>
                <div className="grid gap-sm @md:grid-cols-2">
                  <div data-path={`${where}.name`}>
                    <Field
                      label="Name"
                      rows={1}
                      value={source.name}
                      placeholder="e.g. Yoshiura et al. 2006"
                      onChange={(name) => setSource(index, { name })}
                    />
                  </div>
                  <div data-path={`${where}.url`}>
                    <Field
                      label="Link"
                      rows={1}
                      value={source.url}
                      placeholder="https://…"
                      onChange={(url) => setSource(index, { url })}
                    />
                  </div>
                </div>
                <div data-path={`${where}.reference`}>
                  <Field
                    label="Reference"
                    rows={2}
                    value={source.reference}
                    onChange={(reference) => setSource(index, { reference })}
                  />
                </div>
                <div data-path={`${where}.notes`}>
                  <Field
                    label="Notes (shown under the source)"
                    rows={2}
                    value={source.notes}
                    onChange={(notes) => setSource(index, { notes })}
                  />
                </div>
                <div className="grid gap-sm @md:grid-cols-2">
                  <div data-path={`${where}.pmid`}>
                    <Field
                      label="PMID (optional)"
                      rows={1}
                      value={source.pmid ?? ''}
                      onChange={(pmid) => setSource(index, { pmid })}
                    />
                  </div>
                  <Field
                    label="DOI (optional)"
                    rows={1}
                    value={source.doi ?? ''}
                    onChange={(doi) => setSource(index, { doi })}
                  />
                </div>
              </div>
            );
          })}
        </FoldGroup>

        <FoldGroup
          id="findings"
          reset={{
            value: draft.evidence.findings,
            apply: (saved: ManualDraft['evidence']['findings']) =>
              onChange((current) => ({
                ...current,
                evidence: { ...current.evidence, findings: saved },
              })),
          }}
          title="Findings"
          count={draft.evidence.findings.length}
          summary="every place in a source you have linked"
          open={open.findings}
          onToggle={() => toggle('findings')}
          actions={
            draft.evidence.sources.length > 0 ? (
              <Button
                variant="secondary"
                onClick={() =>
                  onChange((current) => ({
                    ...current,
                    evidence: {
                      ...current.evidence,
                      findings: [
                        ...current.evidence.findings,
                        emptyFinding(current),
                      ],
                    },
                  }))
                }
              >
                + Add finding
              </Button>
            ) : null
          }
        >
          {draft.evidence.findings.length === 0 ? (
            <p className="ui-detail-note" data-path="evidence.findings">
              No finding yet: link a field to a place in a source (🔗) and it
              appears here. A marker needs at least one.
            </p>
          ) : null}
          <div className="grid gap-sm md:ui-scroll-area md:max-h-[40rem]">
            {draft.evidence.findings.map((finding, index) => {
              const where = `evidence.findings.${finding.id}`;
              return (
                <div
                  key={finding.id}
                  className="ui-panel-subtle grid min-w-0 gap-sm"
                  data-path={where}
                >
                  <div className="flex items-center justify-between gap-sm">
                    <p className="ui-item-title">{finding.id}</p>
                    <Button
                      variant="secondary"
                      onClick={() =>
                        void removeEvidence('findings', finding.id)
                      }
                    >
                      Remove
                    </Button>
                  </div>
                  <div className="grid gap-sm @md:grid-cols-2">
                    <div className="ui-filter-label">
                      <label htmlFor={`${ids}-${finding.id}-source`}>
                        Source
                      </label>
                      <Dropdown
                        id={`${ids}-${finding.id}-source`}
                        value={finding.source_id}
                        placeholder="choose a source"
                        onChange={(source_id) =>
                          setFinding(index, { source_id })
                        }
                        options={draft.evidence.sources.map((source) => ({
                          value: source.id,
                          label: `${source.id} ${source.name}`,
                        }))}
                      />
                    </div>
                    <div className="ui-filter-label">
                      <label htmlFor={`${ids}-${finding.id}-support`}>
                        Kind
                      </label>
                      <Dropdown
                        id={`${ids}-${finding.id}-support`}
                        value={finding.support}
                        onChange={(support) => setFinding(index, { support })}
                        options={supports.map((value) => ({
                          value,
                          label: capitalize(value),
                        }))}
                      />
                    </div>
                  </div>
                  <Field
                    label="Where (page, section, table, figure…)"
                    rows={1}
                    value={finding.locator}
                    onChange={(locator) => setFinding(index, { locator })}
                  />
                  <Field
                    label="Quote (exact words, optional)"
                    rows={2}
                    value={finding.quote ?? ''}
                    onChange={(quote) => setFinding(index, { quote })}
                  />
                  <Field
                    label="Says (what this place states)"
                    rows={2}
                    value={finding.statement}
                    onChange={(statement) => setFinding(index, { statement })}
                  />
                </div>
              );
            })}
          </div>
        </FoldGroup>

        {firstPass ? (
          <div className="ui-panel flex flex-wrap items-center gap-sm p-md">
            <span className="ui-detail-note">
              Linked: {coverage.linked} of {coverage.total} fields
            </span>
            <Button
              className="ml-auto"
              disabled={
                firstPass.taken ||
                Boolean(firstPass.blocked) ||
                firstPass.isTaking
              }
              onClick={firstPass.onTake}
            >
              {firstPass.taken
                ? 'First pass taken'
                : firstPass.isTaking
                  ? 'Taking the first pass…'
                  : 'Finish first pass'}
            </Button>
            <p className="ui-detail-note w-full wrap-anywhere" role="status">
              {firstPass.message ||
                (firstPass.taken
                  ? 'The first pass of this draft is in curation/first-pass/manual; it is taken once and never replaced.'
                  : '') ||
                (firstPass.blocked
                  ? `Finish first pass waits: ${firstPass.blocked}.`
                  : '') ||
                'Copies this draft to curation/first-pass/manual once, as the experiment asks; it is never replaced.'}
            </p>
          </div>
        ) : null}
      </div>
      {links.popup}
    </FieldLinksContext.Provider>
  );
}

export default ManualEditor;
