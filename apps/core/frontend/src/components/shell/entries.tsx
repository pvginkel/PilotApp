/**
 * The navigation, by the entries of the apps in their list (apps.ts), in its two forms: icons in the top bar, white,
 * each one's name its tooltip and what a screen reader says, with a line under the one that the page is in and a
 * faint one under a hovered one (F160.1); and on a phone the tab line at the foot, with the entries that are for one
 * (F175.5). Each has a dot on its icon's corner while Core has its badge for the person (F175.4), and nothing here takes
 * one away. A press on the entry that the page is in does nothing. A press with a key held or the middle button is the
 * browser's own, which opens the address where the person was in the entry last where it opens a link.
 */

import { useMemo, type MouseEvent, type SVGAttributes } from 'react';
import { TabLine } from 'pilot-ui';
import type { Entry } from '@/lib/apps';

/** An entry's icon, which its list has as a whole SVG: that one fills the SVG around it, which has the size. */
function EntryIcon({ icon, ...props }: SVGAttributes<SVGSVGElement> & { icon: string }) {
  return <svg {...props} dangerouslySetInnerHTML={{ __html: icon }} />;
}

interface EntriesProps {
  entries: Entry[];
  /** The entry that the page is in; none where it is in none. */
  current: Entry | undefined;
  /** The badges that the person has now, by the words that the apps gave. */
  dots: readonly string[];
  onGo: (entry: Entry) => void;
}

/** What a screen reader says of the dot at an entry, where it has one now. */
const dotAt = ({ badge }: Entry, dots: readonly string[]): string | undefined => (badge && dots.includes(badge.entry) ? badge.says : undefined);

interface BarEntriesProps extends EntriesProps {
  /** The address of an entry's link. */
  addressOf: (entry: Entry) => string;
}

export function BarEntries({ entries, current, dots, onGo, addressOf }: BarEntriesProps) {
  const press = (event: MouseEvent, entry: Entry) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (entry !== current) onGo(entry);
  };
  return (
    <nav className="screens" aria-label="Screens" data-testid="shell.entries">
      {entries.map((entry) => (
        <a
          key={entry.address}
          href={addressOf(entry)}
          className={entry === current ? 'active' : undefined}
          aria-current={entry === current ? 'page' : undefined}
          title={entry.title}
          aria-label={entry.title}
          onClick={(event) => press(event, entry)}
        >
          <span className="screen-ico">
            <EntryIcon icon={entry.icon} className="icon" aria-hidden="true" />
            <Dot says={dotAt(entry, dots)} />
          </span>
        </a>
      ))}
    </nav>
  );
}

function Dot({ says }: { says: string | undefined }) {
  return says && <span className="unread" role="img" aria-label={says} data-testid="shell.entries.unread" />;
}

export function PhoneEntries({ entries, current, dots, onGo }: EntriesProps) {
  // An icon is a component, which stays the same one as a dot comes or goes.
  const tabs = useMemo(
    () =>
      entries.map(({ address, title, icon }) => ({
        key: address,
        name: title,
        icon: (props: SVGAttributes<SVGSVGElement>) => <EntryIcon icon={icon} {...props} />,
      })),
    [entries],
  );
  const go = (address: string) => {
    if (address !== current?.address) onGo(entries.find((entry) => entry.address === address)!);
  };
  return (
    <TabLine
      label="Pilot's screens"
      tabs={tabs.map((tab, index) => ({ ...tab, dot: dotAt(entries[index], dots) }))}
      shown={current?.address ?? ''}
      onTab={go}
      keyboardUp={false}
      testId="shell.tabs"
    />
  );
}
