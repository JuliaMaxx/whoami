import { useState } from 'react';

import Button from '../Button';
import { isWide } from '../../utils/screen';
import {
  type EntryLike,
  SECTION_GROUPS,
  SECTION_GROUP_LABELS,
  type SectionGroup,
  movedOrder,
  reorderLinks,
  sectionPath,
  sectionsIn,
  withSections,
} from '../../utils/entryFields';
import { Field, ItemTools } from './EditorParts';
import GroupFindings from './GroupFindings';

type Props<E extends EntryLike> = {
  entry: E;
  onChange: (update: (current: E) => E) => void;
  // The entry's findings, for each section's finding list.
  findings: { id: string; name: string }[];
};

// The titled paragraphs of the five groups (Simple, Genetic, Technical,
// Practical takeaway, Research spotlight), each group in its own fold: add,
// remove (never the last of a group) and move them; their links move with
// them.
function SectionsEditor<E extends EntryLike>({
  entry,
  onChange,
  findings,
}: Props<E>) {
  // On a wide screen the first group starts open; on a phone none does.
  const [firstOpen] = useState(isWide);

  function reorder(group: SectionGroup, order: number[]) {
    onChange((current) => {
      const sections = sectionsIn(current, group);
      const next = withSections(
        current,
        group,
        order.map((old) => sections[old]) as typeof sections,
      );
      return {
        ...next,
        citations: reorderLinks(
          current.citations ?? {},
          `texts.${group}`,
          order,
        ),
      };
    });
  }

  function update(
    group: SectionGroup,
    index: number,
    change: Partial<{ title: string; body: string; finding_ids: string[] }>,
  ) {
    onChange((current) => {
      const sections = sectionsIn(current, group);
      return withSections(
        current,
        group,
        sections.map((section, position) =>
          position === index ? { ...section, ...change } : section,
        ) as typeof sections,
      );
    });
  }

  function add(group: SectionGroup) {
    onChange((current) => {
      const sections = sectionsIn(current, group);
      return withSections(current, group, [
        ...sections,
        { title: '', body: '', finding_ids: [] },
      ] as typeof sections);
    });
  }

  return (
    <>
      {SECTION_GROUPS.map((group, groupIndex) => {
        const sections = sectionsIn(entry, group);
        const name = SECTION_GROUP_LABELS[group];
        return (
          // Each group folds: five open at once make a very long page. It is
          // a <details>, so jumping to a missing field can open it.
          <details
            key={group}
            className="ui-fold border-t border-border pt-md"
            data-path={`texts.${group}`}
            open={firstOpen && groupIndex === 0}
          >
            <summary className="ui-eyebrow">
              {name} · {sections.length}
            </summary>
            <div className="mt-sm grid gap-sm">
              {sections.map((section, index) => {
                const title = section.title.trim() || 'untitled';
                return (
                  <div
                    key={`${group}-${index}`}
                    className="ui-panel-subtle grid min-w-0 gap-sm"
                  >
                    <div className="flex items-start justify-between gap-sm">
                      <p className="ui-item-title min-w-0 wrap-anywhere">
                        {index + 1} · {title}
                      </p>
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
                          reorder(group, movedOrder(sections.length, from, to))
                        }
                        onRemove={(at) =>
                          reorder(
                            group,
                            sections
                              .map((_, position) => position)
                              .filter((position) => position !== at),
                          )
                        }
                      />
                    </div>
                    <Field
                      label="Title"
                      rows={1}
                      path={`${sectionPath(group, index)}.title`}
                      value={section.title}
                      onChange={(value) =>
                        update(group, index, { title: value })
                      }
                    />
                    <Field
                      label="Body"
                      rows={4}
                      path={`${sectionPath(group, index)}.body`}
                      value={section.body}
                      onChange={(body) => update(group, index, { body })}
                    />
                    <GroupFindings
                      label={`Findings of ${name} section ${index + 1}`}
                      ids={section.finding_ids ?? []}
                      findings={findings}
                      onChange={(ids) =>
                        update(group, index, { finding_ids: ids })
                      }
                    />
                  </div>
                );
              })}
              {sections.length === 0 ? (
                <p className="ui-detail-note">No section yet.</p>
              ) : null}
              <div>
                <Button variant="secondary" onClick={() => add(group)}>
                  + Add section
                </Button>
              </div>
            </div>
          </details>
        );
      })}
    </>
  );
}

export default SectionsEditor;
