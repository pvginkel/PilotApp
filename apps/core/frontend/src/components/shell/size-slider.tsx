/**
 * The UI's size (pilot-ui's size.ts): a slider between a small A and a large one, its one thumb at the
 * page's step, its track filled in the primary up to the thumb's middle. A tap and the arrows zoom
 * the page at once; a drag moves the thumb alone and zooms the page once let go, so that the page
 * does not scale under the pointer.
 */

import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { SIZES, useSize } from 'pilot-ui';
import { SIZE } from '@/lib/look';

export function SizeSlider() {
  const [size, choose] = useSize(SIZE);
  /** The step a drag holds the thumb at, before it is let go. */
  const [held, setHeld] = useState<number | null>(null);
  const range = useRef<HTMLInputElement>(null);
  // React's onChange is the input's `input`, a drag's every move; the page zooms on its `change`.
  useEffect(() => {
    const input = range.current!;
    const letGo = () => {
      choose(Number(input.value));
      setHeld(null);
    };
    input.addEventListener('change', letGo);
    return () => input.removeEventListener('change', letGo);
  }, [choose]);
  const step = held ?? size;
  return (
    <label className="menu-field">
      Size
      <span className="size-steps">
        <span className="size-a small" aria-hidden>
          A
        </span>
        <input
          ref={range}
          type="range"
          className="size-range"
          min={0}
          max={SIZES.length - 1}
          step={1}
          value={step}
          onChange={(event) => setHeld(Number(event.target.value))}
          aria-label="Size"
          aria-valuetext={`${Math.round(SIZES[step] * 100)}%`}
          style={{ '--fill': `calc(8px + (100% - 16px) * ${step / (SIZES.length - 1)})` } as CSSProperties}
          data-testid="shell.profile.size"
        />
        <span className="size-a large" aria-hidden>
          A
        </span>
      </span>
    </label>
  );
}
