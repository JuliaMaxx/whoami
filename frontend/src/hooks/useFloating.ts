import { useLayoutEffect, useRef } from 'react';

// Space kept between a floating panel and the edge of the screen or card.
const MARGIN = 8;

type Options = {
  open: boolean;
  // Where it goes when there is room; it flips to the other side otherwise.
  placement: 'top' | 'bottom';
  // 'anchor': as wide as the anchor (a menu); a number: that many rem at most.
  width: 'anchor' | number;
  // Stay inside the nearest `[data-tooltip-boundary]` card or panel too.
  boundary?: boolean;
  // Cap the height to the room left and let the panel scroll (a menu).
  fitHeight?: boolean;
  gap?: number;
};

function remToPx(rem: number) {
  return (
    rem *
    (parseFloat(getComputedStyle(document.documentElement).fontSize) || 16)
  );
}

// Positions a portal panel next to its anchor: above or below (flipped when
// there is no room), always inside the screen with an 8 px margin, and inside
// the nearest card marked as a tooltip boundary when asked. It follows scrolls
// (of the page and of any scroll area, so a panel is never cut off by one) and
// window resizes. It writes the position straight to the panel's style, so
// moving it never re-renders the component.
//
// Returns the two refs: `anchor` for the element the panel belongs to (the
// "i" button, a dropdown trigger), `floating` for the panel, rendered in a
// portal with `position: fixed`.
function useFloating<A extends HTMLElement, F extends HTMLElement>({
  open,
  placement,
  width,
  boundary = false,
  fitHeight = false,
  gap = MARGIN,
}: Options) {
  const anchor = useRef<A>(null);
  const floating = useRef<F>(null);

  useLayoutEffect(() => {
    if (!open) {
      return undefined;
    }
    // The panel's own CSS height cap (a menu's max-h), read once while no
    // inline cap is set: measuring with the inline cap cleared would force a
    // layout that resets the menu's scroll position.
    let cssCap = Infinity;
    if (floating.current) {
      floating.current.style.maxHeight = '';
      cssCap =
        parseFloat(getComputedStyle(floating.current).maxHeight) || Infinity;
    }

    function update() {
      const trigger = anchor.current;
      const panel = floating.current;
      if (!trigger || !panel) {
        return;
      }
      const rect = trigger.getBoundingClientRect();
      const screenWidth = document.documentElement.clientWidth;
      const screenHeight = window.innerHeight;

      let minX = MARGIN;
      let maxX = screenWidth - MARGIN;
      const card = boundary ? trigger.closest('[data-tooltip-boundary]') : null;
      if (card) {
        const box = card.getBoundingClientRect();
        minX = Math.max(minX, box.left + MARGIN);
        maxX = Math.min(maxX, box.right - MARGIN);
      }
      if (maxX - minX < 120) {
        // A card too narrow to hold a panel: the screen is the limit.
        minX = MARGIN;
        maxX = screenWidth - MARGIN;
      }

      const panelWidth =
        width === 'anchor'
          ? Math.min(rect.width, screenWidth - 2 * MARGIN)
          : Math.min(remToPx(width), maxX - minX);
      panel.style.position = 'fixed';
      panel.style.width = `${panelWidth}px`;
      // The full height, also while an inline cap makes the panel scroll.
      const borders = panel.offsetHeight - panel.clientHeight;
      const height = Math.min(panel.scrollHeight + borders, cssCap);

      const above = rect.top - gap - MARGIN;
      const below = screenHeight - rect.bottom - gap - MARGIN;
      // The preferred side when it fits, else the other side when that fits,
      // else whichever side has more room.
      const fitsAbove = height <= above;
      const fitsBelow = height <= below;
      const goUp =
        placement === 'top'
          ? fitsAbove || (!fitsBelow && above >= below)
          : !fitsBelow && (fitsAbove || above > below);
      const room = Math.max(goUp ? above : below, 0);
      let shown = height;
      if (fitHeight && height > room) {
        panel.style.maxHeight = `${room}px`;
        shown = room;
      } else {
        panel.style.maxHeight = '';
      }

      const centre = rect.left + rect.width / 2 - panelWidth / 2;
      const preferredLeft = width === 'anchor' ? rect.left : centre;
      const left = Math.max(
        minX,
        Math.min(preferredLeft, Math.max(minX, maxX - panelWidth)),
      );
      panel.style.left = `${left}px`;
      panel.style.top = `${goUp ? rect.top - gap - shown : rect.bottom + gap}px`;
      panel.dataset.placement = goUp ? 'top' : 'bottom';
    }

    // A scroll inside the panel (a long menu) does not move it.
    function onScroll(event: Event) {
      if (!floating.current?.contains(event.target as Node)) {
        update();
      }
    }

    update();
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', update);
    return () => {
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', update);
    };
  }, [open, placement, width, boundary, fitHeight, gap]);

  return { anchor, floating };
}

export default useFloating;
