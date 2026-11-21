import { useEffect, useState } from 'react';

// A screen from a tablet up: the editors start with more of their folds open
// there; on a phone everything starts folded.
export function isWide() {
  return (
    typeof window !== 'undefined' &&
    window.matchMedia('(min-width: 768px)').matches
  );
}

// Whether a media query matches now, following the window as it resizes.
export function useMediaQuery(query: string) {
  const [matches, setMatches] = useState(
    () => typeof window !== 'undefined' && window.matchMedia(query).matches,
  );
  useEffect(() => {
    const list = window.matchMedia(query);
    const update = () => setMatches(list.matches);
    update();
    list.addEventListener('change', update);
    return () => list.removeEventListener('change', update);
  }, [query]);
  return matches;
}
