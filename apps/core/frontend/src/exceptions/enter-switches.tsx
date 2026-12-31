/** The profile page's rows for Enter in a chat (enter.ts): a switch for each of the two, over what the keys do there now. */

import { useSetting } from 'pilot-ui';
import { ProfileSwitch } from '@/components/people/profile-switch';
import { ENTER_CHATS } from '@/exceptions/enter';

export function EnterSwitches() {
  return ENTER_CHATS.map((chat) => <EnterSwitch key={chat.field} {...chat} />);
}

function EnterSwitch({ field, words, sends }: (typeof ENTER_CHATS)[number]) {
  const [on, turn] = useSetting(sends);
  return (
    <>
      <dt>Enter in {words}</dt>
      <dd>
        <ProfileSwitch
          words="Enter sends"
          name={`Enter sends in ${words}`}
          on={on}
          onTurn={turn}
          note={`In this browser Enter ${on ? 'sends and Ctrl+Enter breaks the line' : 'breaks the line and Ctrl+Enter sends'}, Cmd+Enter on a Mac.`}
          testId={`profile.enter.${field}`}
        />
      </dd>
    </>
  );
}
