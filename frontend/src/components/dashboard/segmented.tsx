/**
 * A choice of which one holds, in the dashboard's form of the app's segmented tabs (the mockup's
 * `.dash-seg`): a rounded track, the one that holds on the primary's tint; each a button, pressed
 * where it holds.
 */

import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

interface Option<T> {
  value: T;
  label: ReactNode;
  /** What it shows, its tooltip. */
  title?: string;
  testId: string;
}

interface SegmentedProps<T> {
  label: string;
  options: readonly Option<T>[];
  value: T;
  onChange: (value: T) => void;
  /** A size down, beside another choice it belongs to. */
  small?: boolean;
  /** None of it can be picked. */
  disabled?: boolean;
}

export function Segmented<T>({ label, options, value, onChange, small = false, disabled = false }: SegmentedProps<T>) {
  return (
    <div className={cn('dash-seg', small && 'small')} role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.testId}
          type="button"
          className={cn(option.value === value && 'on')}
          aria-pressed={option.value === value}
          title={option.title}
          disabled={disabled}
          onClick={() => onChange(option.value)}
          data-testid={option.testId}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
