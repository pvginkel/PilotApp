import type { Locator, Page } from '@playwright/test';
import type { FormTestEvent } from '@/lib/test/test-events';
import { waitForUiState, waitTestEvent } from '../helpers';
import { projectAddress } from '../projects';
import { etaPopParts } from './timeline-page';

type Act = 'join' | 'leave' | 'finish' | 'reopen' | 'take-over' | 'archive' | 'bring-back';
type Ask = Exclude<Act, 'join' | 'leave'>;

/**
 * A project's head (F2), auto pilot's switch, on a phone the menu's first row (F4.5), its dialog and its warning triangle (F4), the plan popover its
 * step button opens (F3), the plan's notes (F2.7), the members and the count they fold to in a
 * tight head (F2.5), the badge of the time its running work still takes (F156.8), the unattended flag's icon (F151.1), and the project's menu and the dialogs it opens (F2.4). On a phone the head is
 * one line, its donut alone standing for the step button (F2.8, F3.7).
 */
export class ProjectHeadPage {
  readonly root: Locator;
  readonly name: Locator;
  /** The badge of the time the project's running work still takes, after its name, and the figures it opens (F156.8, F156.13). */
  readonly eta: Locator;
  readonly etaPop: ReturnType<typeof etaPopParts>;
  readonly ticket: Locator;
  readonly repo: Locator;
  readonly draft: Locator;
  readonly archived: Locator;
  readonly finished: Locator;
  /** The head's switch, off a phone. */
  readonly autopilot: Locator;
  /** The switch as the menu's row, on a phone (F4.5). */
  readonly autopilotRow: Locator;
  readonly autopilotWarning: Locator;
  /** The triangle's words, which a tap on it shows on a phone (F4.3). */
  readonly autopilotWarningPopover: Locator;
  /** The unattended flag's icon (F151.1). */
  readonly unattended: Locator;
  /** The switch's question as it turns on while confirmations it would take are open (F4.2). */
  readonly autopilotDialog: { root: Locator; backdrop: Locator; title: Locator; lines: Locator; note: Locator; no: Locator; yes: Locator };
  readonly step: Locator;
  readonly ring: Locator;
  /** A phone's donut, alone, showing the Plan tab. */
  readonly donut: Locator;
  readonly plan: Locator;
  /** The plan popover's body, which scrolls. */
  readonly planBody: Locator;
  readonly planHeading: Locator;
  readonly planSteps: Locator;
  readonly members: Locator;
  readonly memberAvatars: Locator;
  readonly membersMore: Locator;
  readonly notesButton: Locator;
  readonly notes: Locator;
  readonly menuButton: Locator;
  readonly menu: Locator;
  /** Every row of the menu, auto pilot's among them. */
  readonly menuItems: Locator;

  constructor(private readonly page: Page) {
    this.root = page.getByTestId('project.head');
    this.name = page.getByTestId('project.name');
    this.eta = page.getByTestId('project.eta');
    this.etaPop = etaPopParts(page, 'project.eta');
    this.ticket = page.getByTestId('project.ticket');
    this.repo = page.getByTestId('project.repo');
    this.draft = page.getByTestId('project.draft');
    this.archived = page.getByTestId('project.archived');
    this.finished = page.getByTestId('project.finished');
    this.autopilot = page.getByTestId('project.autopilot');
    this.autopilotRow = page.getByTestId('project.menu.autopilot');
    this.autopilotWarning = page.getByTestId('project.autopilot.warning');
    this.autopilotWarningPopover = page.getByTestId('project.autopilot.warning.popover');
    this.unattended = page.getByTestId('project.unattended');
    this.autopilotDialog = {
      root: page.getByTestId('project.autopilot-dialog'),
      backdrop: page.getByTestId('project.autopilot-dialog.backdrop'),
      title: page.getByTestId('project.autopilot-dialog.title'),
      lines: page.getByTestId('project.autopilot-dialog.line'),
      note: page.getByTestId('project.autopilot-dialog.note'),
      no: page.getByTestId('project.autopilot-dialog.no'),
      yes: page.getByTestId('project.autopilot-dialog.yes'),
    };
    this.step = page.getByTestId('project.step');
    this.ring = page.getByTestId('project.step.ring');
    this.donut = page.getByTestId('project.donut');
    this.plan = page.getByTestId('project.plan');
    this.planBody = page.getByTestId('project.plan.body');
    this.planHeading = page.getByTestId('project.plan.heading');
    this.planSteps = page.getByTestId('project.plan.step');
    this.members = page.getByTestId('project.members');
    this.membersMore = page.getByTestId('project.members.more');
    this.memberAvatars = this.members.locator('.avatar:not([data-testid="project.members.more"])');
    this.notesButton = page.getByTestId('project.notes.button');
    this.notes = page.getByTestId('project.notes');
    this.menuButton = page.getByTestId('project.menu.button');
    this.menu = page.getByTestId('project.menu');
    this.menuItems = this.menu.locator('[role="menuitem"], [role="menuitemcheckbox"]');
  }

  /** Opens a project at its own address, once its head is read. */
  async open(id: string): Promise<void> {
    await this.page.goto(projectAddress(id));
    await waitForUiState(this.page, 'project.head', 'ready');
  }

  /** The test ids of the head's controls, its buttons and the links drawn as one, in their order, once its menu, the last, is drawn. */
  async controls(): Promise<(string | null)[]> {
    await this.menuButton.waitFor();
    return this.root.locator('button, a.btn').evaluateAll((controls) => controls.map((control) => control.getAttribute('data-testid')));
  }

  /** The plan popover's step titled `title`, with its link icon and Discuss, the sticky note, a button as its whole row is, and the notes a press shows. */
  planStep(title: string): { root: Locator; link: Locator; discuss: Locator; notesButton: Locator; notes: Locator } {
    const root = this.planSteps.filter({ has: this.page.getByTestId('project.plan.step.title').getByText(title, { exact: true }) });
    return {
      root,
      /** The row's link icon and Discuss, putting the task into the chat (F187.1); each note's are `.note.link` and `.note.discuss` in `notes`. */
      link: root.getByTestId('project.plan.step.link'),
      discuss: root.getByTestId('project.plan.step.discuss'),
      notesButton: root.getByTestId('project.plan.step.notes-button'),
      notes: root.getByTestId('project.plan.step.notes'),
    };
  }

  menuItem(act: Act): Locator {
    return this.page.getByTestId(`project.menu.${act}`);
  }

  /** Chooses `act` in the project's menu; Join and Leave are done once the head and the list show it. */
  async choose(act: Act): Promise<void> {
    await this.menuButton.click();
    const done = act === 'join' || act === 'leave' ? this.written(act) : undefined;
    await this.menuItem(act).click();
    await done;
  }

  /** Chooses `ask` in the project's menu with the keyboard: Enter on the menu's button, then on the item. */
  async chooseWithKeys(ask: Ask): Promise<void> {
    await this.menuButton.focus();
    await this.page.keyboard.press('Enter');
    await this.menuItem(ask).focus();
    await this.page.keyboard.press('Enter');
  }

  /** The dialog the menu opens to ask before `ask`. */
  dialog(ask: Ask): { root: Locator; backdrop: Locator; title: Locator; lines: Locator; note: Locator; cancel: Locator; confirm: Locator } {
    const id = `project.${ask}-dialog`;
    return {
      root: this.page.getByTestId(id),
      backdrop: this.page.getByTestId(`${id}.backdrop`),
      title: this.page.getByTestId(`${id}.title`),
      lines: this.page.getByTestId(`${id}.line`),
      note: this.page.getByTestId(`${id}.note`),
      cancel: this.page.getByTestId(`${id}.cancel`),
      confirm: this.page.getByTestId(`${id}.confirm`),
    };
  }

  /** Confirms the dialog open for `ask`, done once the head and the list show it. */
  async confirm(ask: Ask): Promise<void> {
    const done = this.written(ask);
    await this.dialog(ask).confirm.click();
    await done;
  }

  private written(act: Act): Promise<FormTestEvent> {
    return waitTestEvent<FormTestEvent>(this.page, 'form', (event) => event.formId === `project.${act}` && event.phase === 'success');
  }
}
