/**
 * The operator's project glyph (2026-12-04), the Projects screen's mark: a roadmap's staggered steps
 * in a frame's corners, in Lucide's form, its stroke and its caps, but not of Lucide's set (the
 * mockup's `project` icon in `app.js`). The app's `ProjectIcon` stays the mark of a project itself.
 */

import type { SVGAttributes } from 'react';

const STEPS = ['M3 7V5a2 2 0 0 1 2-2h2', 'M17 3h2a2 2 0 0 1 2 2v2', 'M21 17v2a2 2 0 0 1-2 2h-2', 'M7 21H5a2 2 0 0 1-2-2v-2', 'M7 8h5', 'M10 12h5', 'M13 16h4'];

export function ProjectGlyph(props: SVGAttributes<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" {...props}>
      {STEPS.map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
