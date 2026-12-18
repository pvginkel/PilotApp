import type { Locator, Page } from '@playwright/test';
import type { FormTestEvent, UiStateTestEvent } from '@/lib/test/test-events';
import { waitTestEvent } from '../helpers';
import { projectAddress } from '../projects';

/**
 * A conversation's transcript in the overlay (F150.24), at its own address: off a phone the session
 * log's popover over the tab showing, a dialog, on a phone a view. Its head with "Conversation", the
 * conversation's id its tooltip, over the environment's chip, a work item's, with its icon and
 * popover, the session where the call named one and "Open" or "Closed", Stop while Pilot answers,
 * off a phone the cross; its body the transcript as a chat's, the caller's messages under the
 * environment's name and Pilot's replies with their cue, phantom and end, and the line where it
 * closed.
 */
export class ConversationPage {
  readonly overlay: Locator;
  readonly head: Locator;
  readonly title: Locator;
  /** The line under the title: the environment's chip, the session, "Open" or "Closed". */
  readonly sub: Locator;
  readonly environment: Locator;
  readonly environmentIcon: Locator;
  readonly environmentPopover: Locator;
  readonly session: Locator;
  readonly state: Locator;
  readonly stop: Locator;
  readonly close: Locator;
  readonly body: Locator;
  readonly transcript: Locator;
  readonly messageTexts: Locator;
  readonly names: Locator;
  readonly texts: Locator;
  readonly phantom: Locator;
  readonly cue: Locator;
  readonly replyEnds: Locator;
  readonly closed: Locator;
  readonly failed: Locator;

  constructor(private readonly page: Page) {
    // A dialog, never a tab, which it may lie over.
    this.overlay = page.locator('[data-testid="overlay"][role="dialog"]');
    this.head = this.overlay.getByTestId('overlay.head');
    this.title = this.overlay.getByTestId('overlay.title');
    this.sub = this.overlay.getByTestId('overlay.sub');
    this.environment = this.head.getByTestId('conversation.environment');
    this.environmentIcon = this.head.getByTestId('conversation.environment.icon');
    this.environmentPopover = this.head.getByTestId('conversation.environment.popover');
    this.session = this.head.getByTestId('conversation.session');
    this.state = this.head.getByTestId('conversation.state');
    this.stop = this.head.getByTestId('conversation.stop');
    this.close = this.overlay.getByTestId('overlay.close');
    this.body = this.overlay.getByTestId('overlay.body');
    this.transcript = this.overlay.getByTestId('conversation');
    this.messageTexts = this.transcript.getByTestId('chat.person.text');
    this.names = this.transcript.getByTestId('chat.person.name');
    this.texts = this.transcript.getByTestId('chat.text');
    this.phantom = this.transcript.getByTestId('chat.phantom');
    this.cue = this.transcript.getByTestId('chat.cue');
    this.replyEnds = this.transcript.getByTestId('chat.answer.end');
    this.closed = this.transcript.getByTestId('chat.closed');
    this.failed = this.overlay.getByTestId('overlay.failed');
  }

  /** Opens the conversation's transcript at its address, once its stream reads live on the browser's connection. */
  async open(projectId: string, conversationId: string): Promise<void> {
    const live = this.live(conversationId);
    await this.page.goto(conversationAddress(projectId, conversationId));
    await live;
  }

  /** The next time the conversation's stream has read its records with its view on the browser's connection, so that what is written after it comes live. */
  live(conversationId: string): Promise<UiStateTestEvent> {
    return waitTestEvent<UiStateTestEvent>(
      this.page,
      'ui_state',
      (event) => event.scope === 'chat.section' && event.phase === 'ready' && event.metadata?.chat === conversationId && event.metadata.live === true,
    );
  }

  /** The server's next answer taking a conversation's Stop, as the browser has it. */
  stopped(): Promise<FormTestEvent> {
    return waitTestEvent<FormTestEvent>(this.page, 'form', (event) => event.formId === 'conversation.stop' && event.phase === 'success');
  }
}

/** A conversation's address under its project's, by its id (F150.24). */
export function conversationAddress(projectId: string, conversationId: string): string {
  return `${projectAddress(projectId)}/conversations/${conversationId}`;
}
