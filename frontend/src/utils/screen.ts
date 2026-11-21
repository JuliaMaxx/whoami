// A screen from a tablet up: the editors start with more of their folds open
// there; on a phone everything starts folded.
export function isWide() {
  return (
    typeof window !== 'undefined' &&
    window.matchMedia('(min-width: 768px)').matches
  );
}
