/**
 * Where a chat runs, as its row's second line names it (F178.2): the environment and the folder in
 * their one form (F176.14), the environment's name as the fleet has it now, or its id in mono where
 * it has none; one the fleet no longer holds by the name the server last read for it. The tooltip is
 * the two as text. A Pilot chat's is Pilot's mark and "Pilot", its tooltip "Pilot" (F181.1).
 */

import { EnvWhere, PilotWhere } from '@/components/environments/env-where';
import type { ListedChat } from '@/hooks/use-chat-list';
import { whereText, type Fleet, type Named } from '@/lib/fleet';

interface ChatWhereProps {
  chat: Pick<ListedChat, 'kind' | 'environment' | 'cwd'>;
  fleet: Fleet | undefined;
  className: string;
  testId: string;
}

export function ChatWhere({ chat, fleet, className, testId }: ChatWhereProps) {
  if (chat.kind === 'pilot') {
    return (
      <span className={className} title="Pilot" data-testid={testId}>
        <PilotWhere testId={testId} />
      </span>
    );
  }
  // A chat in an environment's names both.
  const environment = chat.environment!;
  const folder = chat.cwd!;
  // The server names an environment KubeCoder gave no name by its id.
  const env: Named = fleet?.environments.find((each) => each.env_id === environment.id) ?? {
    env_id: environment.id,
    name: environment.name === environment.id ? null : environment.name,
  };
  return (
    <span className={className} title={whereText(env, folder)} data-testid={testId}>
      <EnvWhere env={env} folder={folder} testId={testId} />
    </span>
  );
}
