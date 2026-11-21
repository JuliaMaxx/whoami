import { type MouseEvent, useEffect, useId, useState } from 'react';
import { createPortal } from 'react-dom';

import useFloating from '../hooks/useFloating';

type Props = {
  content: string;
};

// The panel's width in rem (the theme's --width-tooltip).
const TOOLTIP_WIDTH_REM = 12.5;

// An "i" button with an explanation. The panel lives in a portal with a fixed
// position, so no card, scroll area or screen edge cuts it off: it opens
// above (below when there is no room) and stays inside the screen and inside
// the nearest card marked `data-tooltip-boundary`.
//
// It opens on mouse hover and on keyboard focus. A click or tap pins it open
// (another one closes it) without following a link around the button; Escape
// or a tap anywhere else closes it.
function InfoTooltip({ content }: Props) {
  const id = useId();
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [pinned, setPinned] = useState(false);
  const open = hovered || focused || pinned;

  const { anchor: buttonRef, floating: panelRef } = useFloating<
    HTMLButtonElement,
    HTMLSpanElement
  >({
    open,
    placement: 'top',
    width: TOOLTIP_WIDTH_REM,
    boundary: true,
  });

  useEffect(() => {
    if (!open) {
      return undefined;
    }

    function close() {
      setHovered(false);
      setFocused(false);
      setPinned(false);
    }

    function handleKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        close();
      }
    }

    function handlePointer(event: PointerEvent) {
      const target = event.target as Node;
      // A tap on the panel closes it on its click (below), so the click
      // cannot fall through to a link under a panel already gone.
      if (
        !buttonRef.current?.contains(target) &&
        !panelRef.current?.contains(target)
      ) {
        close();
      }
    }

    window.addEventListener('keydown', handleKey);
    window.addEventListener('pointerdown', handlePointer);
    return () => {
      window.removeEventListener('keydown', handleKey);
      window.removeEventListener('pointerdown', handlePointer);
    };
  }, [open, buttonRef, panelRef]);

  function handleClick(event: MouseEvent<HTMLButtonElement>) {
    // The "i" may sit inside a card link: a tap shows the text instead.
    event.preventDefault();
    event.stopPropagation();
    setPinned((current) => !current);
    setHovered(false);
  }

  return (
    <span className="inline-flex items-center">
      <button
        ref={buttonRef}
        type="button"
        aria-label="More information"
        aria-describedby={id}
        aria-expanded={open}
        className="ui-tooltip-trigger"
        onClick={handleClick}
        onPointerEnter={(event) => {
          if (event.pointerType === 'mouse') {
            setHovered(true);
          }
        }}
        onPointerLeave={(event) => {
          if (event.pointerType === 'mouse') {
            setHovered(false);
          }
        }}
        // A tap focuses the button too; only keyboard focus opens it.
        onFocus={(event) =>
          setFocused(event.currentTarget.matches(':focus-visible'))
        }
        onBlur={() => {
          setFocused(false);
          setPinned(false);
        }}
      >
        i
      </button>
      {createPortal(
        <span
          ref={panelRef}
          id={id}
          role="tooltip"
          hidden={!open}
          className="ui-tooltip-panel"
          // The panel sits over the card: a tap on it closes it and must not
          // reach the card's link, to which React bubbles events from this
          // portal.
          onClick={(event) => {
            event.preventDefault();
            event.stopPropagation();
            setHovered(false);
            setFocused(false);
            setPinned(false);
          }}
        >
          {content}
        </span>,
        document.body,
      )}
    </span>
  );
}

export default InfoTooltip;
