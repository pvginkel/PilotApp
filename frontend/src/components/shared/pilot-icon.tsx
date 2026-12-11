import { PILOT_MARK } from '@/components/shared/pilot-mark';

/** Pilot's mark without the avatar's circle, at an icon's size. */
export function PilotIcon() {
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
      {PILOT_MARK.map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
