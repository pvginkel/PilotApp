/**
 * A tab's status icon (F1.3, F141.1) and the pause (F141.2), off a phone: the project's status as one
 * icon, on no draft and no finished project; a click or a key asks first, in the app's one question
 * under the icon (F67.1; ask.browser.test.tsx), its act Pause or Resume in the primary with its glyph
 * and no mark of Pilot's work (F59.3), the icon holding that glyph on its hover's tint while it asks,
 * the pause glyph under the pointer before a pause and the play glyph before a resume; the question
 * dropped once the act is through, the focus back on the icon; Cancel, Esc, the icon and a press
 * outside only dismiss it, the tab not opened; an archived project's icon is its status alone. Under a
 * finger it is status-icon.touch.test.tsx's, and that the act pauses the project and the list is read
 * again, tests/projects/project-status.spec.ts's.
 */

import { useLocation } from '@tanstack/react-router';
import { describe, expect, onTestFinished, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import type { ProjectTab } from '@/hooks/use-projects';
import { cssColour } from 'pilot-ui/testing/colours';
import { held } from 'pilot-ui/testing/held';
import { mount } from '@/testing/mount';
import { Column, projectTab, Tile } from '@/testing/project-list';

/** The address the page stands at, another project's. */
const ON_SCREEN = '/projects/on-screen';
const TINT = 'hsl(var(--muted-foreground) / 0.15)';

const Address = () => <output data-testid="address">{useLocation().pathname}</output>;

/** A project's tab in the side column, `over` its fields; `read` draws it again with what the list reads next. */
async function listed({ over = {}, ...tile }: { over?: Partial<ProjectTab> } & Omit<Parameters<typeof Tile>[0], 'project'> = {}) {
  const column = (project: ProjectTab) => (
    <>
      <Address />
      <Column width={300}>
        <Tile project={project} {...tile} />
      </Column>
    </>
  );
  const screen = await mount(column(projectTab(over)), { at: ON_SCREEN });
  return {
    read: (next: Partial<ProjectTab>) => screen.rerender(column(projectTab({ ...over, ...next }))),
    icon: screen.getByTestId('projects.tab.status-icon'),
    rest: screen.getByTestId('projects.tab.status-icon.rest'),
    hover: screen.getByTestId('projects.tab.status-icon.hover'),
    name: screen.getByTestId('projects.tab.name'),
    address: screen.getByTestId('address'),
    ask: {
      root: page.getByTestId('projects.tab.pause-ask'),
      yes: page.getByTestId('projects.tab.pause-ask.yes'),
      cancel: page.getByTestId('projects.tab.pause-ask.cancel'),
    },
  };
}

const backgroundOf = (locator: Locator) => getComputedStyle(locator.element()).backgroundColor;

describe('A tab’s status icon', () => {
  test.each([
    ['idle', 'Idle · Pause the project'],
    ['done', 'Every step done · Pause the project'],
    ['paused', 'Paused · Resume the project'],
    ['waiting_on_you', 'Waiting on you · Pause the project'],
  ] as const)('is the project’s status, a button that says it and its act: %s, “%s”', async (status, label) => {
    const { icon, rest, hover } = await listed({ over: { status } });
    await expect.element(icon).toHaveAttribute('data-status', status);
    await expect.element(icon).toHaveAttribute('role', 'button');
    await expect.element(icon).toHaveAttribute('aria-label', label);
    await expect.element(rest).toHaveAttribute('data-glyph', status);
    await expect.element(rest).toBeVisible();
    await expect.element(hover).not.toBeVisible();
  });

  test('stands on no draft and no finished project, which have no status', async () => {
    for (const state of ['draft', 'finished'] as const) {
      const { name, icon } = await listed({ over: { id: state, name: state, state, status: null } });
      await expect.element(name.getByText(state)).toBeVisible();
      expect(icon.query()).toBeNull();
    }
  });

  test('a click asks first, its act Pause in the primary with the pause glyph and no mark, the icon holding that glyph on its hover’s tint; once the act is through the question drops, the focus back on the icon; a click asks Resume, the play glyph there; the tab is not opened', async () => {
    const [pause, resume] = [held(), held()];
    const turn = vi.fn((_: string, kind: string) => (kind === 'paused' ? pause.promise : resume.promise));
    const { read, icon, rest, hover, address, ask } = await listed({ onTurn: turn });
    const own = backgroundOf(icon);

    await icon.hover();
    await expect.element(hover).toBeVisible();
    await expect.element(hover).toHaveAttribute('data-glyph', 'pause');
    await expect.element(rest).not.toBeVisible();

    await icon.click();
    await expect.element(ask.root).toHaveTextContent('PauseCancel');
    await expect.element(ask.yes).toHaveClass('btn-primary');
    await expect.element(ask.yes).toHaveAttribute('title', 'Pause the project');
    await expect.element(ask.yes.css('svg')).toHaveClass('lucide-pause');
    await ask.yes.hover();
    expect(ask.yes.css('.job-glyph').query()).toBeNull();
    await expect.element(ask.cancel).toHaveFocus();
    await expect.element(icon).toHaveAttribute('aria-expanded', 'true');
    // The mouse is on the question, not on the icon, which holds the glyph it asks for on its hover's tint.
    await expect.element(hover).toBeVisible();
    await expect.element(rest).not.toBeVisible();
    await expect.poll(() => backgroundOf(icon)).toBe(cssColour(TINT));
    expect(own).not.toBe(cssColour(TINT));
    expect(turn).not.toHaveBeenCalled();

    await ask.yes.click();
    expect(turn.mock.calls).toEqual([['camping', 'paused']]);
    await expect.element(ask.root).toBeVisible();
    await read({ status: 'paused' });
    pause.resolve();
    await expect.element(ask.root).not.toBeInTheDocument();
    await expect.element(icon).toHaveFocus();
    await expect.element(icon).toHaveAttribute('data-status', 'paused');
    await expect.element(icon).toHaveAttribute('aria-busy', 'false');
    await expect.element(hover).toHaveAttribute('data-glyph', 'play');
    await expect.element(address).toHaveTextContent(ON_SCREEN);

    await icon.click();
    await expect.element(ask.root).toHaveTextContent('ResumeCancel');
    await expect.element(ask.yes).toHaveClass('btn-primary');
    await expect.element(ask.yes).toHaveAttribute('title', 'Resume the project');
    await expect.element(ask.yes.css('svg')).toHaveClass('lucide-play');
    await expect.element(hover).toHaveAttribute('data-glyph', 'play');
    await expect.element(hover).toBeVisible();
    await ask.yes.click();
    expect(turn.mock.calls.slice(1)).toEqual([['camping', 'resumed']]);
    await read({ status: 'idle' });
    resume.resolve();
    await expect.element(ask.root).not.toBeInTheDocument();
    await expect.element(icon).toHaveAttribute('data-status', 'idle');
    await expect.element(hover).toHaveAttribute('data-glyph', 'pause');
    await expect.element(address).toHaveTextContent(ON_SCREEN);

    // Away from the pointer, the status's own glyph.
    await userEvent.unhover(icon);
    await expect.element(rest).toBeVisible();
    await expect.element(rest).toHaveAttribute('data-glyph', 'idle');
    await expect.element(hover).not.toBeVisible();
  });

  test('Cancel, Esc, the icon again and a press outside only dismiss the question: nothing is paused, nothing under it acts, the tab is not opened, and the focus is back on the icon', async () => {
    const turn = vi.fn(() => Promise.resolve());
    const { icon, name, address, ask } = await listed({ onTurn: turn });
    const heard = vi.fn();
    document.addEventListener('click', heard);
    onTestFinished(() => document.removeEventListener('click', heard));

    for (const dismiss of [
      () => ask.cancel.click(),
      () => userEvent.keyboard('{Escape}'),
      () => icon.click({ force: true }),
      // The tab's name, its link to the project, under the layer.
      () => name.click({ force: true }),
    ]) {
      await icon.click();
      await expect.element(ask.cancel).toHaveFocus();
      heard.mockClear();
      await dismiss();
      await expect.element(ask.root).not.toBeInTheDocument();
      await expect.element(icon).toHaveFocus();
      await expect.element(icon).toHaveAttribute('aria-expanded', 'false');
      expect(heard).not.toHaveBeenCalled();
      await expect.element(address).toHaveTextContent(ON_SCREEN);
    }
    expect(turn).not.toHaveBeenCalled();
  });

  test('Enter asks to pause and Space to resume, the tab not opened', async () => {
    const turn = vi.fn(() => Promise.resolve());
    const { read, icon, address, ask } = await listed({ onTurn: turn });
    const focus = (locator: Locator) => (locator.element() as HTMLElement).focus();

    focus(icon);
    await userEvent.keyboard('{Enter}');
    await expect.element(ask.yes).toHaveTextContent('Pause');
    await expect.element(ask.cancel).toHaveFocus();
    focus(ask.yes);
    await userEvent.keyboard('{Enter}');
    expect(turn.mock.calls).toEqual([['camping', 'paused']]);
    await expect.element(ask.root).not.toBeInTheDocument();
    await expect.element(icon).toHaveFocus();

    await read({ status: 'paused' });
    await userEvent.keyboard(' ');
    await expect.element(ask.yes).toHaveTextContent('Resume');
    focus(ask.yes);
    await userEvent.keyboard(' ');
    expect(turn.mock.calls.slice(1)).toEqual([['camping', 'resumed']]);
    await expect.element(ask.root).not.toBeInTheDocument();
    await expect.element(address).toHaveTextContent(ON_SCREEN);
  });

  test('on an archived project is its status alone, not the pause', async () => {
    const { icon, hover } = await listed({ over: { status: 'paused' }, archived: true });
    await expect.element(icon).toHaveAttribute('data-status', 'paused');
    await expect.element(icon).toHaveAttribute('role', 'img');
    await expect.element(icon).toHaveAttribute('aria-label', 'Paused');
    expect(hover.query()).toBeNull();
  });
});
