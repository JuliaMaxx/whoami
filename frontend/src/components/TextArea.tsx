import {
  type TextareaHTMLAttributes,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
} from 'react';

type Props = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, 'onChange'> & {
  value: string;
  onChange: (value: string) => void;
};

// A text box that grows with its text up to the `ui-textarea` cap (14rem),
// then scrolls. CSS `field-sizing: content` would do this, but only Chromium
// has it, so the height is set from the content after each change, and again
// when the box's width changes (a resized window, a folded group opened).
function TextArea({
  value,
  onChange,
  className = '',
  rows = 2,
  ...props
}: Props) {
  const ref = useRef<HTMLTextAreaElement>(null);

  const fit = useCallback(() => {
    const box = ref.current;
    // A hidden box (inside a folded group) has nothing to measure yet.
    if (!box || box.clientWidth === 0) {
      return;
    }
    box.style.height = 'auto';
    // scrollHeight leaves out the borders; the box is border-box sized.
    const borders = box.offsetHeight - box.clientHeight;
    box.style.height = `${box.scrollHeight + borders}px`;
  }, []);

  useLayoutEffect(fit, [value, fit]);

  useEffect(() => {
    const box = ref.current;
    if (!box || typeof ResizeObserver === 'undefined') {
      return undefined;
    }
    let width = box.clientWidth;
    const observer = new ResizeObserver(() => {
      if (box.clientWidth !== width) {
        width = box.clientWidth;
        fit();
      }
    });
    observer.observe(box);
    return () => observer.disconnect();
  }, [fit]);

  return (
    <textarea
      ref={ref}
      rows={rows}
      className={`ui-textarea ${className}`.trim()}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      {...props}
    />
  );
}

export default TextArea;
