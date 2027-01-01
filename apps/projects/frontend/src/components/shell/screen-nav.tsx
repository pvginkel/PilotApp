/**
 * The screens' tabs in the top bar after Pilot's name (F160.1, F175.1, D347): Projects, Chat and
 * Dashboard, each an icon alone, white, the operator's project glyph, message-square-text and
 * chart-column; the name is each tab's tooltip and accessible name, the open one's too. A white
 * line under its icon marks the one showing, and the faint line a hovered one. Chat's carries its
 * dot on its icon's corner while any chat holds a reply the person has not seen (F175.4). A press
 * on one not showing is a new entry in the browser's history (F160.4, F175.2), carrying none of the
 * app's state; a press with a key held or the middle button is the browser's own, its link opened
 * where the browser opens one.
 */

import type { ComponentType, MouseEvent, SVGAttributes } from 'react';
import { useRouter } from '@tanstack/react-router';
import { ChartColumn, MessageSquareText } from 'lucide-react';
import { ProjectGlyph } from '@/components/shared/project-glyph';
import { useChatTabDot } from '@/hooks/use-chat-tab-dot';
import type { Screens } from '@/hooks/use-screens';
import type { Screen } from '@/lib/screens';

const TABS: { screen: Screen; label: string; Icon: ComponentType<SVGAttributes<SVGSVGElement>> }[] = [
  { screen: 'projects', label: 'Projects', Icon: ProjectGlyph },
  { screen: 'chat', label: 'Chat', Icon: MessageSquareText },
  { screen: 'dashboard', label: 'Dashboard', Icon: ChartColumn },
];

export function ScreenNav({ screens }: { screens: Screens }) {
  return <ScreenTabs screens={screens} dot={useChatTabDot()} />;
}

/** The tabs, Chat's with its `dot`. */
export function ScreenTabs({ screens, dot }: { screens: Screens; dot: boolean }) {
  const router = useRouter();
  const go = (event: MouseEvent, screen: Screen) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (screen !== screens.shown) router.history.push(screens.href[screen], {});
  };
  return (
    <nav className="screens" aria-label="Screens" data-testid="shell.screens">
      {TABS.map(({ screen, label, Icon }) => (
        <a
          key={screen}
          href={router.history.createHref(screens.href[screen])}
          className={screen === screens.shown ? 'active' : undefined}
          aria-current={screen === screens.shown ? 'page' : undefined}
          title={label}
          aria-label={label}
          onClick={(event) => go(event, screen)}
          data-testid={`shell.screens.${screen}`}
        >
          <span className="screen-ico">
            <Icon className="icon" aria-hidden="true" />
            {screen === 'chat' && dot && <span className="unread" role="img" aria-label="Unread reply" data-testid="shell.screens.chat.unread" />}
          </span>
        </a>
      ))}
    </nav>
  );
}
