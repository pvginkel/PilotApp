/**
 * Auto pilot's mark, on what the switch would answer (F4.4) and on the switch in a phone's project
 * menu (F4.5): the mockup's (`mockup/autopilot-may-take.svg`, `apMark()`), used as it is there:
 * Pilot's mark with Lucide's zap, filled, at its foot, cut out of the mark.
 */

import { useId } from 'react';
import { PILOT_MARK } from '@/components/shared/pilot-mark';

const ZAP =
  'M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z';
const ZAP_AT = 'translate(10.9 10.4) scale(.55)';

export function AutopilotIcon() {
  // A mask's id is the document's: each mark cuts its own bolt out with a mask of its own.
  const mask = `ap-knockout-${useId().replace(/[^\w-]/g, '')}`;
  return (
    <svg
      className="icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <defs>
        <mask id={mask} maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24">
          <rect width="24" height="24" fill="#fff" />
          <path transform={ZAP_AT} d={ZAP} fill="#000" stroke="#000" strokeWidth={10.9} strokeLinejoin="round" />
        </mask>
      </defs>
      <g mask={`url(#${mask})`}>
        {PILOT_MARK.map((d) => (
          <path key={d} d={d} />
        ))}
      </g>
      <path transform={ZAP_AT} d={ZAP} fill="currentColor" strokeWidth={1.82} />
    </svg>
  );
}
