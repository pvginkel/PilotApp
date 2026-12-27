/** Which chats have the bar over their composer, their environment gone (F180.5); the bar is components/chats/gone-environment.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { goneEnvironment, type OpenChat } from '@/hooks/use-open-chat';

const CHAT: OpenChat = {
  id: '00000000-0000-4000-8000-0000000000c1',
  kind: 'pilot',
  title: 'What is open?',
  environment: null,
  cwd: null,
  answering: false,
  running: true,
  unread: false,
  last_message_at: '2026-10-20T09:00:00Z',
  model: 'opus',
  reasoning_effort: 'xhigh',
  people: [],
};

test('a chat’s environment is gone where the fleet no longer has it: neither one that stopped nor a chat with Pilot', () => {
  const environment: NonNullable<OpenChat['environment']> = { id: 'env-1', name: 'example-1', repo: 'example/Camp', gone: true };
  const camp: OpenChat = { ...CHAT, kind: 'environment', title: 'Is the fire out?', cwd: '/work/Camp', environment };
  expect(goneEnvironment(camp)).toEqual(environment);
  expect(goneEnvironment({ ...camp, running: false, environment: { ...environment, gone: false } })).toBeNull();
  expect(goneEnvironment(CHAT)).toBeNull();
});
