import { type KeyboardEvent, useEffect, useId, useState } from 'react';
import { createPortal } from 'react-dom';

import arrowDownIcon from '../assets/icons/arrow-down.svg';
import arrowDownAccentIcon from '../assets/icons/arrow-down-accent.svg';
import arrowUpAccentIcon from '../assets/icons/arrow-up-accent.svg';
import useFloating from '../hooks/useFloating';

export type DropdownOption<T extends string> = {
  value: T;
  label: string;
  // A disabled option stays visible with the reason it cannot be picked.
  disabled?: boolean;
  reason?: string;
  // A line under the option (a model's size and notes).
  description?: string;
};

type Props<T extends string> = {
  value: T;
  onChange: (value: T) => void;
  options: DropdownOption<T>[];
  // The trigger's id, so a <label htmlFor> names it.
  id?: string;
  ariaLabel?: string;
  // Shown when no option has the value.
  placeholder?: string;
  disabled?: boolean;
  className?: string;
  // The menu's width in rem when it should be wider than the button (long
  // labels behind a small trigger); default: as wide as the button.
  menuWidth?: number;
};

// The app's one dropdown (filters, forms, the model picker): a button that
// opens a list of options. The menu lives in a portal with a fixed position,
// so it flips up near the bottom of the screen and no scroll area cuts it
// off. Keyboard: arrows, Home and End move, Enter or Space picks, Escape and
// Tab close; focus stays on the button (a select-only combobox).
function Dropdown<T extends string>({
  value,
  onChange,
  options,
  id,
  ariaLabel,
  placeholder = 'Choose…',
  disabled = false,
  className = '',
  menuWidth,
}: Props<T>) {
  const ownId = useId();
  const menuId = `${ownId}-menu`;
  const optionId = (index: number) => `${ownId}-option-${index}`;
  const [isOpen, setIsOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const selectedIndex = options.findIndex((option) => option.value === value);
  const selected = options[selectedIndex];
  const open = isOpen && !disabled;

  const { anchor: triggerRef, floating: menuRef } = useFloating<
    HTMLButtonElement,
    HTMLDivElement
  >({
    open,
    placement: 'bottom',
    width: menuWidth ?? 'anchor',
    fitHeight: true,
  });

  useEffect(() => {
    if (!open) {
      return undefined;
    }

    function handlePointerDown(event: PointerEvent) {
      const target = event.target as Node;
      if (
        !triggerRef.current?.contains(target) &&
        !menuRef.current?.contains(target)
      ) {
        setIsOpen(false);
      }
    }

    window.addEventListener('pointerdown', handlePointerDown);
    return () => window.removeEventListener('pointerdown', handlePointerDown);
  }, [open, triggerRef, menuRef]);

  // Keep the active option in view while the arrows move through a long list.
  useEffect(() => {
    if (open && active >= 0) {
      document
        .getElementById(optionId(active))
        ?.scrollIntoView({ block: 'nearest' });
    }
    // optionId only depends on the stable ownId.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, active]);

  const enabled = options
    .map((option, index) => (option.disabled ? -1 : index))
    .filter((index) => index >= 0);

  function openMenu(start: number) {
    setActive(start);
    setIsOpen(true);
  }

  function pick(index: number) {
    const option = options[index];
    if (!option || option.disabled) {
      return;
    }
    // Like a native select: the option already chosen changes nothing.
    if (option.value !== value) {
      onChange(option.value);
    }
    setIsOpen(false);
  }

  function step(direction: 1 | -1) {
    if (enabled.length === 0) {
      return;
    }
    const position = enabled.indexOf(active);
    const next =
      position === -1
        ? direction === 1
          ? 0
          : enabled.length - 1
        : Math.min(Math.max(position + direction, 0), enabled.length - 1);
    setActive(enabled[next]);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    const { key } = event;
    if (!open) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(key)) {
        event.preventDefault();
        openMenu(
          selectedIndex >= 0 && !options[selectedIndex].disabled
            ? selectedIndex
            : (enabled[0] ?? -1),
        );
      } else if (key === 'Home' || key === 'End') {
        event.preventDefault();
        openMenu(
          (key === 'Home' ? enabled[0] : enabled[enabled.length - 1]) ?? -1,
        );
      }
      return;
    }
    if (key === 'ArrowDown' || key === 'ArrowUp') {
      event.preventDefault();
      step(key === 'ArrowDown' ? 1 : -1);
    } else if (key === 'Home' || key === 'End') {
      event.preventDefault();
      setActive(
        (key === 'Home' ? enabled[0] : enabled[enabled.length - 1]) ?? -1,
      );
    } else if (key === 'Enter' || key === ' ') {
      event.preventDefault();
      pick(active);
    } else if (key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      setIsOpen(false);
    } else if (key === 'Tab') {
      setIsOpen(false);
    }
  }

  return (
    <div className={`relative min-w-0 ${className}`.trim()}>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        role="combobox"
        className="ui-dropdown-trigger group disabled:cursor-not-allowed disabled:opacity-50"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={menuId}
        aria-activedescendant={
          open && active >= 0 ? optionId(active) : undefined
        }
        disabled={disabled}
        onClick={() => (open ? setIsOpen(false) : openMenu(selectedIndex))}
        onKeyDown={handleKeyDown}
        // Space would click the button on key up and close the menu again.
        onKeyUp={(event) => {
          if (event.key === ' ') {
            event.preventDefault();
          }
        }}
      >
        <span
          className={`ui-dropdown-trigger-label ${
            selected ? '' : 'font-normal text-content-faint'
          }`}
        >
          {selected ? selected.label : placeholder}
        </span>
        <span aria-hidden="true">
          <img
            src={arrowDownIcon}
            alt=""
            className="ui-icon group-hover:hidden group-aria-expanded:hidden"
          />
          <img
            src={arrowDownAccentIcon}
            alt=""
            className="ui-icon hidden group-hover:block group-aria-expanded:hidden"
          />
          <img
            src={arrowUpAccentIcon}
            alt=""
            className="ui-icon hidden group-hover:hidden group-aria-expanded:block"
          />
        </span>
      </button>

      {open
        ? createPortal(
            <div
              ref={menuRef}
              id={menuId}
              className="ui-dropdown-menu"
              role="listbox"
              aria-label={ariaLabel}
            >
              {options.map((option, index) => {
                const isSelected = option.value === value;
                const classes = [
                  'ui-dropdown-option',
                  isSelected ? 'ui-dropdown-option-selected' : '',
                  index === active && !option.disabled
                    ? 'ui-dropdown-option-active'
                    : '',
                  option.disabled ? 'ui-dropdown-option-disabled' : '',
                ];

                return (
                  <div
                    key={option.value}
                    id={optionId(index)}
                    role="option"
                    aria-selected={isSelected}
                    aria-disabled={option.disabled || undefined}
                    className={classes.join(' ').trim()}
                    // Keep the focus on the button.
                    onMouseDown={(event) => event.preventDefault()}
                    onMouseEnter={() => {
                      if (!option.disabled) {
                        setActive(index);
                      }
                    }}
                    onClick={() => pick(index)}
                  >
                    <span className="min-w-0">
                      <span className="block">{option.label}</span>
                      {option.disabled && option.reason ? (
                        <span className="ui-dropdown-option-note wrap-anywhere">
                          {option.reason}
                        </span>
                      ) : null}
                      {option.description ? (
                        <span className="ui-dropdown-option-note">
                          {option.description}
                        </span>
                      ) : null}
                    </span>
                    {isSelected ? (
                      <span className="ui-dropdown-option-check">Selected</span>
                    ) : null}
                  </div>
                );
              })}
            </div>,
            document.body,
          )
        : null}
    </div>
  );
}

export default Dropdown;
