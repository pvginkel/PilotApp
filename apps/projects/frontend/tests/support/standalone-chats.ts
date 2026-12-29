/**
 * Chat's chats for a spec (F178, F179.3), made through Chat's own routes as a person's first Send
 * makes one (POST /api/projects/ui/chat): by the signed-in person, or by another person on a
 * connection of their own (`Chats.other()`). A Pilot chat's run starts in the store, whose tree
 * `Chats.stock()` readies with the store repo, its folder; a chat in an environment's starts in that
 * environment once its start has listed the chat's folder there, which `inEnvironment()` puts on the
 * environment's tree first, since the fake holds a folder only while a file is in it. Each answers
 * the chat as the server made it and its session's name in its environment once the session works
 * on its first turn, which the spec plays through `controller`; `post()` makes one and waits on
 * nothing. A message goes to a chat as a person sends it (POST /api/projects/ui/chat/<id>/messages),
 * `close()` stops a chat as its close timer does, `read()` marks it seen as a device of the
 * signed-in person's does, `get()` reads a chat as the signed-in person does, and `records()` reads
 * its transcript across its runs.
 */

import { expect, type Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import type { Chats, OtherPerson } from './chats';
import type { Controller } from './controller';

type StandaloneChat = components['schemas']['StandaloneChatSchema.10cbd67'];
type FirstSend = components['schemas']['StandaloneChatSendRequestSchema.10cbd67'];
type Turn = components['schemas']['StandaloneChatTurnSchema.10cbd67'];
type RecordPage = components['schemas']['StandaloneChatRecordPageSchema.10cbd67'];

/** A chat made, and its session's name in its environment. */
interface Made {
  chat: StandaloneChat;
  session: string;
}

export class StandaloneChats {
  constructor(
    private readonly page: Page,
    private readonly backendUrl: string,
    private readonly controller: Controller,
    private readonly chats: Chats,
  ) {}

  /** A chat with Pilot, made by the signed-in person's first Send of `words`, or `by`'s. */
  async pilot(words: string, by?: OtherPerson): Promise<Made> {
    await this.chats.stock();
    return this.made(this.chats.store, { kind: 'pilot', words }, by);
  }

  /** A chat in the environment's `folder`, made by the signed-in person's first Send of `words`, or `by`'s, on the model and effort `runsOn` names, else the server's default. */
  async inEnvironment(envId: string, folder: string, words: string, by?: OtherPerson, runsOn?: Pick<FirstSend, 'model' | 'reasoning_effort'>): Promise<Made> {
    await this.controller.putFile(envId, `${folder}/README.md`, '# Invented\n');
    return this.made(envId, { kind: 'environment', environment_id: envId, cwd: folder, words, ...runsOn }, by);
  }

  /** A chat made by the signed-in person's first Send, its run's start left to go on as it goes. */
  async post(data: FirstSend): Promise<StandaloneChat> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/ui/chat`, { data });
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json()) as StandaloneChat;
  }

  /** A message of the signed-in person's to the chat, which resumes it where it is stopped. */
  async send(chatId: string, words: string): Promise<Turn> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/ui/chat/${chatId}/messages`, { data: { words } });
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json()) as Turn;
  }

  /** The chat stopped now, its open run closed as its close timer closes it (F180.2). */
  async close(chatId: string): Promise<void> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/testing/standalone-chats/${chatId}/close`);
    expect(response.status(), await response.text()).toBe(204);
  }

  /** The chat seen to its end by the signed-in person, as a device of theirs marks it. */
  async read(chatId: string): Promise<void> {
    const response = await this.page.request.put(`${this.backendUrl}/api/projects/ui/chat/${chatId}/read`);
    expect(response.status(), await response.text()).toBe(200);
  }

  /** The chat as the signed-in person reads it, whether it is unread for them among it. */
  async get(chatId: string): Promise<StandaloneChat> {
    const response = await this.page.request.get(`${this.backendUrl}/api/projects/ui/chat/${chatId}`);
    expect(response.status(), await response.text()).toBe(200);
    return (await response.json()) as StandaloneChat;
  }

  /** The chat's runs, and its records across them, each with its run. */
  async records(chatId: string): Promise<RecordPage> {
    const response = await this.page.request.get(`${this.backendUrl}/api/projects/ui/chat/${chatId}/records`, { params: { limit: 1000 } });
    expect(response.status(), await response.text()).toBe(200);
    return (await response.json()) as RecordPage;
  }

  /**
   * The chat `data` makes, and the session it starts in `envId`, once it works on its first turn: the new session whose
   * first message ends with the chat's words, since another chat's run may make one there meanwhile, as an earlier
   * spec's chat resumes where a stop of its environment ended its session.
   */
  private async made(envId: string, data: FirstSend, by: OtherPerson | undefined): Promise<Made> {
    const before = new Set(await this.controller.sessions(envId));
    const chat = by === undefined ? await this.post(data) : await by.startChat(data);
    const began = async (name: string) => (await this.controller.prompts(envId, name))[0]?.endsWith(data.words) === true;
    let session = '';
    await expect
      .poll(async () => {
        session = '';
        for (const name of await this.controller.sessions(envId)) if (!before.has(name) && (await began(name))) session = name;
        return session;
      })
      .not.toBe('');
    await expect.poll(async () => (await this.controller.sessionViews(envId)).find((each) => each.name === session)?.working).toBe(true);
    return { chat, session };
  }
}
