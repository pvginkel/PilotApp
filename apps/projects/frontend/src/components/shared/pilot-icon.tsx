import { PILOT_MARK, PILOT_SALUTE } from '@/components/shared/pilot-mark';

/** Pilot's mark without the avatar's circle, at an icon's size; in salute, the composer's hint's (F44.2). */
export function PilotIcon({ salute = false }: { salute?: boolean }) {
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
      {(salute ? PILOT_SALUTE : PILOT_MARK).map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
