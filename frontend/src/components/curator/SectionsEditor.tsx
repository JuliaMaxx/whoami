import { useState } from 'react';

import Button from '../Button';
import { useListKeys } from '../../hooks/useEditorReset';
import { isWide } from '../../utils/screen';
import {
  type Citations,
  type EntryLike,
  SECTION_GROUPS,
  SECTION_GROUP_LABELS,
  type SectionGroup,
  linksUnder,
  movedOrder,
  reorderLinks,
  sectionPath,
  sectionsIn,
  withLinksUnder,
  withSections,
} from '../../utils/entryFields';
import { Field, ItemTools, SavedReset } from './EditorParts';
import GroupFindings from './GroupFindings';

type Props<E extends EntryLike> = {
  entry: E;
  onChange: (update: (current: E) => E) => void;
  // The entry's findings, for each section's finding list.
  findings: { id: string; name: string }[];
};

type Section = { title: string; body: string; finding_ids?: string[] };

// A section's own links with its place in the path left out, so a moved
// section that is otherwise unchanged reads as unchanged.
function relativeLinks(citations: Citations | undefined, where: string) {
  return Object.fromEntries(
    Object.entries(linksUnder(citations, [`${where}.`])).map(([path, ids]) => [
      path.slice(where.length),
      ids,
    ]),
  );
}

function absoluteLinks(links: Citations, where: string) {
  return Object.fromEntries(
    Object.entries(links).map(([path, ids]) => [`${where}${path}`, ids]),
  );
}

// One of the five groups (Simple, Genetic…) in its own fold: its sections
// keep their keys when moved, each has ↺ for itself and the group ↺ for its
// order, its sections and their links.
function SectionGroupEditor<E extends EntryLike>({
  entry,
  onChange,
  group,
  startOpen,
}: {
  entry: E;
  onChange: (update: (current: E) => E) => void;
  group: SectionGroup;
  startOpen: boolean;
}) {
  const sections = sectionsIn(entry, group) as Section[];
  const name = SECTION_GROUP_LABELS[group];
  const list = useListKeys(sections.length);
  // A reset of the whole group starts its fields afresh.
  const [round, setRound] = useState(0);
  const prefix = `texts.${group}`;

  function reorder(order: number[]) {
    list.reorder(order);
    onChange((current) => {
      const all = sectionsIn(current, group);
      const next = withSections(
        current,
        group,
        order.map((old) => all[old]) as typeof all,
      );
      return {
        ...next,
        citations: reorderLinks(current.citations ?? {}, prefix, order),
      };
    });
  }

  function update(index: number, change: Partial<Section>) {
    onChange((current) => {
      const all = sectionsIn(current, group);
      return withSections(
        current,
        group,
        all.map((section, position) =>
          position === index ? { ...section, ...change } : section,
        ) as typeof all,
      );
    });
  }

  function add() {
    onChange((current) => {
      const all = sectionsIn(current, group);
      return withSections(current, group, [
        ...all,
        { title: '', body: '', finding_ids: [] },
      ] as typeof all);
    });
  }

  return (
    // Each group folds: five open at once make a very long page. It is a
    // <details>, so jumping to a missing field can open it.
    <details
      className="ui-fold border-t border-border pt-md"
      data-path={prefix}
      open={startOpen}
    >
      <summary className="ui-eyebrow">
        {name} · {sections.length}
      </summary>
      <div className="mt-sm flex justify-end">
        <SavedReset
          label={`${name} sections`}
          text={`Reset ${name}`}
          value={{ sections, links: linksUnder(entry.citations, [prefix]) }}
          onReset={(saved) => {
            onChange((current) => ({
              ...withSections(
                current,
                group,
                saved.sections as ReturnType<typeof sectionsIn<E>>,
              ),
              citations: withLinksUnder(
                current.citations,
                [prefix],
                saved.links,
              ),
            }));
            setRound((value) => value + 1);
          }}
        />
      </div>
      <div key={round} className="mt-sm grid gap-sm">
        {sections.map((section, index) => {
          const title = section.title.trim() || 'untitled';
          const where = sectionPath(group, index);
          return (
            <div
              key={list.keys[index]}
              className="ui-panel-subtle grid min-w-0 gap-sm"
            >
              <div className="flex items-start justify-between gap-sm">
                <p className="ui-item-title min-w-0 wrap-anywhere">
                  {index + 1} · {title}
                </p>
                <span className="flex shrink-0 items-center gap-3xs">
                  <SavedReset
                    label={`section “${title}”`}
                    value={{
                      section,
                      links: relativeLinks(entry.citations, where),
                    }}
                    onReset={(saved) =>
                      onChange((current) => {
                        const all = sectionsIn(current, group);
                        const next = withSections(
                          current,
                          group,
                          all.map((item, position) =>
                            position === index ? saved.section : item,
                          ) as typeof all,
                        );
                        return {
                          ...next,
                          citations: withLinksUnder(
                            current.citations,
                            [`${where}.`],
                            absoluteLinks(saved.links, where),
                          ),
                        };
                      })
                    }
                  />
                  <ItemTools
                    index={index}
                    count={sections.length}
                    name={`${name} section ${index + 1}`}
                    canRemove={sections.length > 1}
                    confirm={
                      section.title.trim() || section.body.trim()
                        ? `Remove the section “${title}”?`
                        : undefined
                    }
                    onMove={(from, to) =>
                      reorder(movedOrder(sections.length, from, to))
                    }
                    onRemove={(at) =>
                      reorder(
                        sections
                          .map((_, position) => position)
                          .filter((position) => position !== at),
                      )
                    }
                  />
                </span>
              </div>
              <Field
                label="Title"
                rows={1}
                path={`${where}.title`}
                value={section.title}
                onChange={(value) => update(index, { title: value })}
              />
              <Field
                label="Body"
                rows={4}
                path={`${where}.body`}
                value={section.body}
                onChange={(body) => update(index, { body })}
              />
              <GroupFindings
                label={`the ${name} section ${index + 1}`}
                ids={section.finding_ids ?? []}
                onChange={(ids) => update(index, { finding_ids: ids })}
              />
            </div>
          );
        })}
        {sections.length === 0 ? (
          <p className="ui-detail-note">No section yet.</p>
        ) : null}
        <div>
          <Button variant="secondary" onClick={add}>
            + Add section
          </Button>
        </div>
      </div>
    </details>
  );
}

// The titled paragraphs of the five groups (Simple, Genetic, Technical,
// Practical takeaway, Research spotlight): add, remove (never the last of a
// group), move and reset them; their links move with them.
function SectionsEditor<E extends EntryLike>({ entry, onChange }: Props<E>) {
  // On a wide screen the first group starts open; on a phone none does.
  const [firstOpen] = useState(isWide);
  return (
    <>
      {SECTION_GROUPS.map((group, groupIndex) => (
        <SectionGroupEditor
          key={group}
          entry={entry}
          onChange={onChange}
          group={group}
          startOpen={firstOpen && groupIndex === 0}
        />
      ))}
    </>
  );
}

export default SectionsEditor;
