/**
 * A tab line at the foot of a phone's page (F98.3), each tab its icon over its name, the one
 * showing in the primary's tint, its icon on a pill; a tab's dot, and its count, on the icon's
 * corner. A project's tabs are its first use (`phone-project.tsx`) and the home's its second
 * (`home-tabs.tsx`): a use gives its tabs, the one showing and what a press does. While the
 * keyboard is up the line gives way, the page taking its room (P-378 §7).
 */

import type { ComponentType, SVGAttributes } from 'react';
import { useKeyboardUp } from '@/hooks/use-keyboard';
import { cn } from '@/lib/utils';

interface LineTab<Key extends string> {
  key: Key;
  name: string;
  icon: ComponentType<SVGAttributes<SVGSVGElement>>;
  /** The unread dot stands on it. */
  dot?: boolean;
  /** The count on it, none at 0. */
  count?: number;
}

interface TabLineProps<Key extends string> {
  /** The line's name for a screen reader. */
  label: string;
  tabs: readonly LineTab<Key>[];
  shown: Key;
  onTab: (tab: Key) => void;
  /** The line's test id; a tab's is it and the tab's key, its dot's and its count's after that. */
  testId: string;
}

export function TabLine<Key extends string>({ label, tabs, shown, onTab, testId }: TabLineProps<Key>) {
  if (useKeyboardUp()) return null;
  return (
    <nav className="phone-tabs" role="tablist" aria-label={label} data-testid={testId}>
      {tabs.map(({ key, name, icon: Icon, dot = false, count = 0 }) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={key === shown}
          aria-label={dot ? `${name}, a reply unread` : undefined}
          className={cn('ttab', key === shown && 'on')}
          onClick={() => onTab(key)}
          data-testid={`${testId}.${key}`}
        >
          <span className="pill">
            <Icon className="icon" aria-hidden="true" />
            {dot && <span className="unread" data-testid={`${testId}.${key}.unread`} />}
            {count > 0 && (
              <span className="ptab-count" data-testid={`${testId}.${key}.count`}>
                {count}
              </span>
            )}
          </span>
          {name}
        </button>
      ))}
    </nav>
  );
}
