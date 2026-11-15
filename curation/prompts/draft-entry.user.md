# Draft the trait entry for {{trait_name}}

Trait: {{trait_name}} (id `{{trait_id}}`, category `{{category}}`). Also called: {{synonyms}}. Seed keywords: {{keywords}}.

## Markers (fixed facts: do not add, rename or re-allele any marker)

{{markers}}

## Plan (follow it exactly)

{{plan}}

## Sources

{{sources}}

## Findings (the only evidence; cite them by id in every `finding_ids`)

```json
{{findings}}
```

## Excerpts from the included papers (background for wording only; cite findings, not excerpts)

{{documents}}

## Output

Return one JSON object that validates against this schema, and nothing else.

```json
{{schema}}
```
