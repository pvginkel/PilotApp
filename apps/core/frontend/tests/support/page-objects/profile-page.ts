import type { Locator, Page } from '@playwright/test';
import type { FormTestEvent } from '@/lib/test/test-events';
import { waitTestEvent } from '../helpers';

/** The profile page (F134): the person and their handle, its switches, and on a phone its arrow back. */
export class ProfilePage {
  readonly root: Locator;
  readonly name: Locator;
  readonly handle: Locator;
  /** This browser's notifications. */
  readonly device: Locator;
  readonly alarms: Locator;
  readonly joinCalls: Locator;
  /** Enter in the chat of a project or a draft, and in Chat. */
  readonly enterInProjects: Locator;
  readonly enterInChat: Locator;
  readonly back: Locator;

  constructor(private readonly page: Page) {
    this.root = page.getByTestId('profile');
    this.name = page.getByTestId('profile.name');
    this.handle = page.getByTestId('profile.handle');
    this.device = page.getByTestId('profile.device');
    this.alarms = page.getByTestId('profile.alarms');
    this.joinCalls = page.getByTestId('profile.join-calls');
    this.enterInProjects = page.getByTestId('profile.enter.project');
    this.enterInChat = page.getByTestId('profile.enter.chat');
    this.back = page.getByTestId('shell.back');
  }

  /** Turns the alarms switch; returns once the page has read the person again, the switch turned. */
  async turnAlarms(): Promise<void> {
    const ended = waitTestEvent<FormTestEvent>(this.page, 'form', ({ formId, phase }) => formId === 'people.alarms' && phase === 'success');
    await this.alarms.click();
    await ended;
  }
}
