/**
 * A tab line at the foot of a phone's page (F98.3), each tab its icon over its name, the one showing in the
 * primary's tint, its icon on a pill; a tab's dot, and its count, on the icon's corner. What the tabs are and what
 * a press on one does is the page's to say. While the phone's keyboard is up the line gives way, the page taking
 * its room (P-378 §7).
 */

import type { ComponentType, SVGAttributes } from 'react';
import { cn } from './cn';

interface LineTab<Key extends string> {
  key: Key;
  name: string;
  icon: ComponentType<SVGAttributes<SVGSVGElement>>;
  /** The dot on it, by what a screen reader says of it after the tab's name, as “a reply unread”; none where left out. */
  dot?: string;
  /** The count on it, none at 0. */
  count?: number;
}

interface TabLineProps<Key extends string> {
  /** The line's name for a screen reader. */
  label: string;
  tabs: readonly LineTab<Key>[];
  shown: Key;
  onTab: (tab: Key) => void;
  /** A phone's keyboard is up, which its page can tell. */
  keyboardUp: boolean;
  /** The line's test id; a tab's is it and the tab's key, its dot's and its count's after that. */
  testId: string;
}

export function TabLine<Key extends string>({ label, tabs, shown, onTab, keyboardUp, testId }: TabLineProps<Key>) {
  if (keyboardUp) return null;
  return (
    <nav className="phone-tabs" role="tablist" aria-label={label} data-testid={testId}>
      {tabs.map(({ key, name, icon: Icon, dot, count = 0 }) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={key === shown}
          aria-label={dot && `${name}, ${dot}`}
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
