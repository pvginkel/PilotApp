import type { Locator, Page } from '@playwright/test';
import { topPage } from '../framed-page';
import { waitTestEvent } from '../helpers';
import type { FormTestEvent, UiStateTestEvent } from '@/lib/test/test-events';

/**
 * The profile page (F134), the shell's: the person and their handle, this browser's notifications switch, the alarms
 * switch, the switch *Join projects started on my behalf*, and the two switches for what Enter does in the chats.
 */
export class ProfilePage {
  readonly root: Locator;
  readonly heading: Locator;
  /** On a phone, the arrow to the home that it lies over. */
  readonly back: Locator;
  readonly handle: Locator;
  readonly device: Locator;
  readonly deviceNote: Locator;
  readonly alarms: Locator;
  readonly joinCalls: Locator;
  /** Enter sends in the chat of a project or a draft, and in Chat (D508). */
  readonly enterProject: Locator;
  readonly enterChat: Locator;

  private readonly page: Page;

  constructor(appPage: Page) {
    const page = topPage(appPage);
    this.page = page;
    this.root = page.getByTestId('profile');
    this.heading = this.root.getByRole('heading');
    this.back = page.getByTestId('shell.back');
    this.handle = page.getByTestId('profile.handle');
    this.device = page.getByTestId('profile.device');
    this.deviceNote = page.getByTestId('profile.device.note');
    this.alarms = page.getByTestId('profile.alarms');
    this.joinCalls = page.getByTestId('profile.join-calls');
    this.enterProject = page.getByTestId('profile.enter.project');
    this.enterChat = page.getByTestId('profile.enter.chat');
  }

  /** Opens it, once the signed-in person is read: not at the ready StrictMode's first unmount reports, marked aborted. */
  async open(): Promise<void> {
    await this.page.goto('/profile');
    await waitTestEvent<UiStateTestEvent>(
      this.page,
      'ui_state',
      (event) => event.scope === 'people.self' && event.phase === 'ready' && event.metadata?.status !== 'aborted',
    );
  }

  /** Turns this browser's notifications switch; returns once its turn has ended, as `outcome` expects. */
  async turnDevice(outcome: 'success' | 'error' = 'success'): Promise<FormTestEvent> {
    const ended = this.formEvent('people.device-notifications', outcome);
    await this.device.click();
    return ended;
  }

  /** Turns the alarms switch; returns once the page reads the person again, the switch turned. */
  async turnAlarms(): Promise<void> {
    const ended = this.formEvent('people.alarms', 'success');
    await this.alarms.click();
    await ended;
  }

  /** Turns the switch *Join projects started on my behalf*; returns once the page reads it again, turned. */
  async turnJoinCalls(): Promise<void> {
    const ended = this.formEvent('people.join-calls', 'success');
    await this.joinCalls.click();
    await ended;
  }

  private formEvent(formId: string, phase: 'success' | 'error'): Promise<FormTestEvent> {
    return waitTestEvent<FormTestEvent>(this.page, 'form', (event) => event.formId === formId && event.phase === phase);
  }
}
