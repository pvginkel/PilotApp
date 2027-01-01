/** A switch of the profile page, over a note on what it does. */

import type { ReactNode } from 'react';
import { clsx } from 'clsx';

interface ProfileSwitchProps {
  words: string;
  /** What a screen reader calls it, where the words don't say it by themselves. */
  name?: string;
  on: boolean;
  /** It can't be turned now. */
  isDisabled?: boolean;
  /** Its place stands empty, while nobody knows how it stands. */
  isHidden?: boolean;
  onTurn: (on: boolean) => void;
  note: ReactNode;
  testId: string;
}

export function ProfileSwitch({ words, name, on, isDisabled, isHidden, onTurn, note, testId }: ProfileSwitchProps) {
  return (
    <>
      <button
        type="button"
        className={clsx('switch', isHidden && 'invisible')}
        role="switch"
        aria-label={name}
        aria-checked={on}
        disabled={isDisabled}
        onClick={() => onTurn(!on)}
        data-testid={testId}
      >
        <span className="track">
          <span className="knob" />
        </span>
        {words}
      </button>
      <p data-testid={`${testId}.note`}>{note}</p>
    </>
  );
}
