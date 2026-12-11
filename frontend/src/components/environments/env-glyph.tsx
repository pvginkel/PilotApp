/**
 * An environment's glyph in the picker (F176.3): the env chip's server with a play at its lower
 * right where the environment runs and a square where it does not, a start under way included,
 * hollow and cut out of the server as a button that starts Pilot's work cuts Pilot's mark (the
 * mockup's `envIcon()`, `ENV_KNOCKOUT`). It has no tooltip.
 */

import { CutGlyph, PLAY } from '@/components/shared/job-glyph';

/** Lucide's server, and its square, as the mockup draws them. */
const SERVER = [
  'M4 2h16a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z',
  'M4 14h16a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2z',
  'M6 6h.01',
  'M6 18h.01',
];
const SQUARE = 'M5 7a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2z';

export function EnvGlyph({ running }: { running: boolean }) {
  return <CutGlyph base={SERVER} glyph={running ? PLAY : SQUARE} className={running ? 'env-glyph running' : 'env-glyph'} />;
}
