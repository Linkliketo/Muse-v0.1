import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { cn } from '../../lib/cn';

interface HelpTipProps {
  /** Accessible button label / tooltip purpose. */
  label: string;
  /** Tooltip body (plain text or i18n nodes). */
  content: ReactNode;
  className?: string;
}

interface TipPosition {
  left: number;
  top: number;
  placement: 'above' | 'below';
}

/**
 * Small circular '?' control that keeps technical/legal fine print off the page.
 * Opens on hover (mouse), keyboard focus/tab, or tap/click (pinned toggle; Escape / outside click closes).
 * The bubble is portalled to body as position: fixed so no ancestor overflow can clip it (§13).
 */
export function HelpTip({ label, content, className }: HelpTipProps) {
  const tipId = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const bubbleRef = useRef<HTMLDivElement>(null);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [pos, setPos] = useState<TipPosition | null>(null);
  const open = pinned || hovered || focused;

  const reposition = useCallback(() => {
    const button = buttonRef.current;
    if (!button) return;
    const rect = button.getBoundingClientRect();
    const bubble = bubbleRef.current?.getBoundingClientRect();
    const bubbleWidth = bubble?.width || Math.min(280, window.innerWidth - 16);
    const bubbleHeight = bubble?.height || 56;
    const half = bubbleWidth / 2;
    const preferredX = rect.left + rect.width / 2;
    const left = Math.min(Math.max(preferredX, half + 8), window.innerWidth - half - 8);
    const placement: 'above' | 'below' = rect.top >= bubbleHeight + 24 ? 'above' : 'below';
    const top = placement === 'above' ? rect.top - 10 : rect.bottom + 10;
    setPos({ left, top, placement });
  }, []);

  useLayoutEffect(() => {
    if (!open) {
      setPos(null);
      return;
    }
    reposition();
  }, [open, content, reposition]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (target && (buttonRef.current?.contains(target) || bubbleRef.current?.contains(target))) return;
      setPinned(false);
      setHovered(false);
      setFocused(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setPinned(false);
        setHovered(false);
        setFocused(false);
        buttonRef.current?.blur();
      }
    };
    const onReposition = () => reposition();
    document.addEventListener('pointerdown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    window.addEventListener('resize', onReposition);
    window.addEventListener('scroll', onReposition, true);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('resize', onReposition);
      window.removeEventListener('scroll', onReposition, true);
    };
  }, [open, reposition]);

  const handleClick = () => {
    if (pinned) {
      setPinned(false);
      setFocused(false);
      setHovered(false);
      buttonRef.current?.blur();
    } else {
      setPinned(true);
    }
  };

  const bubble =
    open && pos
      ? createPortal(
          <div
            ref={bubbleRef}
            id={tipId}
            role="tooltip"
            data-testid="help-tip"
            className="soft-chip pointer-events-none fixed z-[80] block max-w-[min(280px,calc(100vw-16px))] rounded-2xl px-3.5 py-2.5 text-left text-xs font-normal leading-relaxed text-fg-secondary"
            style={{
              left: pos.left,
              top: pos.top,
              transform: pos.placement === 'above' ? 'translate(-50%, -100%)' : 'translate(-50%, 0)',
            }}
          >
            {content}
          </div>,
          document.body,
        )
      : null;

  return (
    <span className={cn('inline-flex shrink-0 items-center', className)}>
      <button
        ref={buttonRef}
        type="button"
        aria-label={label}
        aria-describedby={open ? tipId : undefined}
        data-help-tip-trigger="true"
        onClick={handleClick}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        className="btn btn-ghost help-tip-btn"
      >
        <span aria-hidden="true">?</span>
      </button>
      {bubble}
    </span>
  );
}
