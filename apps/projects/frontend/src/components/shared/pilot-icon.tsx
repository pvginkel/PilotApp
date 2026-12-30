import { PILOT_MARK } from 'pilot-ui';

/** Pilot's mark in salute, its hand at its cap, after the composer's "At your service" (F44.2). */
const PILOT_SALUTE = ['M4.5 4c3-2.5 12-2.5 15 0L17 6H7z', 'M7.42 6A5 5 0 1 0 16.58 6', 'M20 21v-2a4 4 0 0 0-4-4h-6l-6-4 3-4H4.5l-3 5 4.5 5v4'];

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
