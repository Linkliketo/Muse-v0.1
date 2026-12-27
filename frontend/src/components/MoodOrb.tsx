import { useRef, type CSSProperties, type PointerEvent } from 'react';
import { cn } from '../lib/cn';

interface MoodOrbProps {
  colorStart: string;
  colorEnd: string;
  /** CSS length, e.g. 220 or '18rem'. */
  size?: number | string;
  className?: string;
  interactive?: boolean;
  label?: string;
}

/**
 * Pearl / grain Mood Orb following PRD §2.6: layered radial gradients,
 * 2–3 % grain, 6–8 s breathing, ≤12 px pointer parallax, 600–900 ms series
 * colour transition, reduced-motion friendly.
 */
export function MoodOrb({ colorStart, colorEnd, size = '18rem', className, interactive = true, label }: MoodOrbProps) {
  const wrapRef = useRef<HTMLDivElement>(null);

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!interactive || !wrapRef.current) return;
    const rect = wrapRef.current.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;
    const px = Math.max(-1, Math.min(1, ((event.clientX - rect.left) / rect.width - 0.5) * 2));
    const py = Math.max(-1, Math.min(1, ((event.clientY - rect.top) / rect.height - 0.5) * 2));
    wrapRef.current.style.setProperty('--orb-px', px.toFixed(3));
    wrapRef.current.style.setProperty('--orb-py', py.toFixed(3));
  };

  const handlePointerLeave = () => {
    if (!wrapRef.current) return;
    wrapRef.current.style.setProperty('--orb-px', '0');
    wrapRef.current.style.setProperty('--orb-py', '0');
  };

  const style = {
    '--orb-size': typeof size === 'number' ? `${size}px` : size,
    '--orb-a': colorStart,
    '--orb-b': colorEnd,
  } as CSSProperties;

  return (
    <div
      ref={wrapRef}
      className={cn('orb-wrap', className)}
      style={style}
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      onPointerCancel={handlePointerLeave}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <div className="orb-glow" />
      <div className="orb-body">
        <div className="orb-inner" />
        <span className="orb-layer orb-layer-a" />
        <span className="orb-layer orb-layer-b" />
        <span className="orb-layer orb-layer-c" />
        <span className="orb-highlight" />
        <span className="orb-grain" />
      </div>
    </div>
  );
}
