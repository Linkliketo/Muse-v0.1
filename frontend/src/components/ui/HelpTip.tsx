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
    const margin = 8;
    const bubbleWidth = bubble?.width || Math.min(280, window.innerWidth - 16);
    const bubbleHeight = bubble?.height || 56;
    const half = bubbleWidth / 2;
    const preferredX = rect.left + rect.width / 2;
    const left = Math.min(Math.max(preferredX, half + margin), window.innerWidth - half - margin);

    // Measure first, then flip/clamp vertically so long tooltips never overflow the viewport.
    let placement: 'above' | 'below';
    let top: number;
    const aboveTop = rect.top - 10;
    const belowTop = rect.bottom + 10;
    if (aboveTop - bubbleHeight >= margin) {
      placement = 'above';
      top = aboveTop;
    } else if (belowTop + bubbleHeight <= window.innerHeight - margin) {
      placement = 'below';
      top = belowTop;
    } else {
      const roomAbove = rect.top - margin;
      const roomBelow = window.innerHeight - rect.bottom - margin;
      if (roomAbove >= roomBelow) {
        placement = 'above';
        top = Math.max(margin + bubbleHeight, aboveTop);
      } else {
        placement = 'below';
        top = Math.min(window.innerHeight - margin - bubbleHeight, belowTop);
      }
    }
    setPos((current) =>
      current && current.left === left && current.top === top && current.placement === placement
        ? current
        : { left, top, placement },
    );
  }, []);

  const setBubbleNode = useCallback(
    (node: HTMLDivElement | null) => {
      bubbleRef.current = node;
      if (node) reposition();
    },
    [reposition],
  );

  useLayoutEffect(() => {
    if (!open) {
      setPos(null);
      return;
    }
    reposition();
  }, [open, content, reposition]);

  // After the portalled bubble mounts (or its content reflows), verify the real box stays inside the
  // viewport and re-clamp horizontally/vertically if needed (long tooltips near edges).
  useLayoutEffect(() => {
    if (!open) return;
    const bubble = bubbleRef.current;
    const button = buttonRef.current;
    if (!bubble || !button) return;
    const rect = bubble.getBoundingClientRect();
    const margin = 8;
    if (
      rect.left < margin ||
      rect.right > window.innerWidth - margin ||
      rect.top < margin ||
      rect.bottom > window.innerHeight - margin
    ) {
      reposition();
    }
  }, [open, pos, content, reposition]);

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
            ref={setBubbleNode}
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
