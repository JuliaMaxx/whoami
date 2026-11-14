"""Research pipeline v2: a trait name in, a complete draft entry out.

Deterministic steps (seed lookup, acquisition, marker resolution, structured
findings, checks) are separated from the two steps a language model may help
with (findings from abstracts, drafting the texts). Every run leaves a folder
with timing, saved responses and the model exchanges, so a run can be audited
and the non-model steps replayed."""
