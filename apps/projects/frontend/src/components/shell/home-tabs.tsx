/**
 * The phone's home tab line (F175.5), at the foot of the home and of Chat's list, a page of the
 * home, in a project's tabs' form: Projects, with the operator's project glyph, and Chat, with
 * message-square-text and its dot on the icon's corner while any chat holds a reply the person has
 * not seen (F175.4). Code and the Dashboard have none on a phone (F160.9). Chat sits over the home
 * as a project's tabs over its Timeline (F175.6): Chat's tab on the home is a new entry over it,
 * and Projects' tab on Chat's list is Back to the home, or the home in the list's place where the
 * list lies on no home's entry, an address typed into a page already open.
 */

import { useRouter } from '@tanstack/react-router';
import { MessageSquareText } from 'lucide-react';
import { TabLine } from 'pilot-ui';
import { ProjectGlyph } from '@/components/shared/project-glyph';
import { useChatTabDot } from '@/hooks/use-chat-tab-dot';
import { useKeyboardUp } from '@/hooks/use-keyboard';
import { OVER_HOME } from '@/hooks/use-phone-home';
import { chatScreenHref } from '@/lib/screens';

type HomeTab = 'projects' | 'chat';

export function HomeTabs({ shown }: { shown: HomeTab }) {
  return <HomeTabLine shown={shown} dot={useChatTabDot()} />;
}

/** The line itself, Chat's tab with its `dot`. */
export function HomeTabLine({ shown, dot }: { shown: HomeTab; dot: boolean }) {
  const router = useRouter();
  const tabs = [
    { key: 'projects' as const, name: 'Projects', icon: ProjectGlyph },
    { key: 'chat' as const, name: 'Chat', icon: MessageSquareText, dot: dot ? 'a reply unread' : undefined },
  ];
  const go = (to: HomeTab) => {
    if (to === shown) return;
    const { history } = router;
    const { href, state } = history.location;
    if (to === 'chat') history.push(chatScreenHref(href), OVER_HOME);
    else if (state.overHome === true) history.back();
    else history.replace('/', {});
  };
  return <TabLine label="Pilot's screens" tabs={tabs} shown={shown} onTab={go} keyboardUp={useKeyboardUp()} testId="home.tabs" />;
}
