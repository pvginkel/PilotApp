/**
 * A chat's status mark (F178.2), on its row and, on a phone, before the title in its view's head
 * (F178.3): running the project tile's filled dot in the success colour, pulsing only while its
 * party answers; stopped a muted square's outline; its tooltip "Running" or "Stopped".
 */

import type { ListedChat } from '@/hooks/use-chat-list';
import { cn } from '@/lib/utils';
import { chatStatusMark } from '@/lib/utils/status-labels';

interface ChatMarkProps {
  chat: Pick<ListedChat, 'running' | 'answering'>;
  testId: string;
}

export function ChatMark({ chat, testId }: ChatMarkProps) {
  const mark = chatStatusMark(chat.running);
  const Icon = mark.icon;
  return (
    <span
      className={cn('cl-mark', chat.running ? 'running' : 'stopped', chat.running && chat.answering && 'answering')}
      role="img"
      aria-label={mark.label}
      title={mark.label}
      data-testid={testId}
    >
      <Icon className="icon" aria-hidden="true" />
    </span>
  );
}
