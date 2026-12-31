/** A switch of the profile page, over a note on what it does. */

import type { ReactNode } from 'react';

interface ProfileSwitchProps {
  words: string;
  /** What a screen reader calls it, where the words don't say it by themselves. */
  name?: string;
  on: boolean;
  onTurn: (on: boolean) => void;
  note: ReactNode;
  testId: string;
}

export function ProfileSwitch({ words, name, on, onTurn, note, testId }: ProfileSwitchProps) {
  return (
    <>
      <button type="button" className="switch" role="switch" aria-label={name} aria-checked={on} onClick={() => onTurn(!on)} data-testid={testId}>
        <span className="track">
          <span className="knob" />
        </span>
        {words}
      </button>
      <p data-testid={`${testId}.note`}>{note}</p>
    </>
  );
}
