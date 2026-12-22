/**
 * The find field (the mockup's `findField()`): one line, the search icon inside its left edge, the
 * one every list that filters as it is typed draws, Chat's list's, the environment picker's, the
 * Environments popup's Create, the project list's head's and its Finished and Archived views', and
 * the panel's Documents tab's. Each use keeps
 * its own filtering and its own keys, `escapeClears` (src/lib/keys.ts) those of a field whose Esc
 * clears it.
 */

import type { KeyboardEvent, Ref } from 'react';
import { Search } from 'lucide-react';

interface FindFieldProps {
  value: string;
  onChange: (text: string) => void;
  placeholder: string;
  /** Its accessible name, where it is not the placeholder. */
  label?: string;
  onKeyDown?: (event: KeyboardEvent<HTMLInputElement>) => void;
  testId: string;
  ref?: Ref<HTMLInputElement>;
}

export function FindField({ value, onChange, placeholder, label = placeholder, onKeyDown, testId, ref }: FindFieldProps) {
  return (
    <label className="find">
      <Search className="icon" aria-hidden="true" />
      <input
        ref={ref}
        type="text"
        placeholder={placeholder}
        aria-label={label}
        autoComplete="off"
        spellCheck={false}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
        data-testid={testId}
      />
    </label>
  );
}
