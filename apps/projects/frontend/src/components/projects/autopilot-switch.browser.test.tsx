/**
 * Auto pilot's switch turning on in a project's head (F4.2): with confirmations it would take open it
 * asks first, in a dialog whose Yes answers them and whose No, Esc or a click beside it leaves them,
 * and asks again at each turn on; with none it asks nothing. The question goes for good once another
 * session turns auto pilot on, finishes or archives the project. That the count is the record's, what
 * the Yes answers there and that another session's change reaches the dialog are
 * tests/projects/autopilot.spec.ts's; a phone's switch is autopilot-row.touch.test.tsx's.
 */

import { useState, type ReactNode } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { AutopilotSwitch } from '@/components/projects/autopilot';
import { KeysList } from '@/components/shell/keys-list';
import { useFlipPress } from '@/hooks/use-autopilot-flip';
import type { ProjectHead } from '@/hooks/use-projects';
import { useKeysListKey } from '@/lib/keys';
import { textsOf } from 'pilot-ui/testing/boxes';
import { held } from 'pilot-ui/testing/held';
import { mount } from '@/testing/mount';
import { projectHead } from '@/testing/project';
import { WholeProjectHead } from '@/testing/project-head';

type OnFlip = Parameters<typeof useFlipPress>[1];

const autopilot = page.getByTestId('project.autopilot');
const dialog = page.getByTestId('project.autopilot-dialog');
const part = (name: string) => page.getByTestId(`project.autopilot-dialog.${name}`);
const [title, lines, no, yes] = [part('title'), part('line'), part('no'), part('yes')];

const flips = (written: () => Promise<void> = () => Promise.resolve()) => vi.fn<OnFlip>(written);

/** The head of a project, its flips the test's call, drawn again with `redraw` as the record's next change leaves it. */
async function drawn(project: Partial<ProjectHead>, onFlip: OnFlip) {
  await page.viewport(1600, 720);
  const head = (over: Partial<ProjectHead>) => <WholeProjectHead project={projectHead({ ...project, ...over })} width={900} onFlip={onFlip} />;
  const screen = await mount(head({}));
  return { redraw: (over: Partial<ProjectHead>) => screen.rerender(head(over)) };
}

describe('Auto pilot turning on', () => {
  test('asks nothing with no open confirmation it would take', async () => {
    const onFlip = flips();
    const { redraw } = await drawn({ autopilot_may_take: 0 }, onFlip);
    await autopilot.click();
    expect(dialog.query()).toBeNull();
    expect(onFlip.mock.calls).toEqual([[{ kind: 'autopilot_on' }]]);
    await redraw({ autopilot: true });
    await expect.element(autopilot).toHaveAttribute('aria-checked', 'true');
    expect(dialog.query()).toBeNull();
  });

  test('asks first with some open, turning nothing yet, the focus on No; under the mouse Yes has the job’s mark for its check, No none', async () => {
    const onFlip = flips();
    await drawn({ autopilot_may_take: 3 }, onFlip);
    await autopilot.click();
    await expect.element(title).toHaveTextContent('Answer what auto pilot would take?');
    expect(textsOf(lines)).toEqual([
      '3 open confirmations ask only because auto pilot is off.',
      'Yes answers them Yes for you, and Pilot goes ahead.',
      'No leaves them open for you to answer.',
    ]);
    await expect.element(part('note')).toHaveTextContent('Auto pilot turns on either way.');
    await expect.element(no).toHaveTextContent('No');
    await expect.element(yes).toHaveTextContent('Yes');
    await expect.element(no).toHaveFocus();
    await expect.element(autopilot).toHaveAttribute('aria-checked', 'false');
    expect(onFlip).not.toHaveBeenCalled();

    // Yes lets Pilot go ahead, its work (F59.3).
    await userEvent.hover(yes);
    await expect.element(yes.css('.job-glyph')).toBeVisible();
    await expect.element(yes.css('.lucide-check')).not.toBeVisible();
    expect(no.css('.job-glyph').query()).toBeNull();
  });

  test('Yes turns it on answering them, the dialog standing with both answers disabled while that is on its way, the focus on the switch after it', async () => {
    const write = held();
    const onFlip = flips(() => write.promise);
    const { redraw } = await drawn({ autopilot_may_take: 2 }, onFlip);
    await autopilot.click();
    await yes.click();
    expect(onFlip.mock.calls).toEqual([[{ kind: 'autopilot_on', answer_confirmations: true }]]);
    await expect.element(yes).toBeDisabled();
    await expect.element(no).toBeDisabled();
    await expect.element(dialog).toBeVisible();

    write.resolve();
    await expect.element(dialog).not.toBeInTheDocument();
    await redraw({ autopilot: true, autopilot_may_take: 0 });
    await expect.element(autopilot).toHaveAttribute('aria-checked', 'true');
    await expect.element(autopilot).toHaveFocus();
  });

  test('No, Esc and a click beside the dialog each turn it on and leave them open; turning it off asks nothing, and it asks again each time it turns on', async () => {
    const onFlip = flips();
    const { redraw } = await drawn({ autopilot_may_take: 1 }, onFlip);
    for (const leave of [() => no.click(), () => userEvent.keyboard('{Escape}'), () => part('backdrop').click({ position: { x: 5, y: 5 } })]) {
      onFlip.mockClear();
      await autopilot.click();
      await expect.element(dialog).toBeVisible();
      expect(textsOf(lines)).toEqual([
        'One open confirmation asks only because auto pilot is off.',
        'Yes answers it Yes for you, and Pilot goes ahead.',
        'No leaves it open for you to answer.',
      ]);
      expect(onFlip).not.toHaveBeenCalled();
      await leave();
      await expect.element(dialog).not.toBeInTheDocument();
      expect(onFlip.mock.calls).toEqual([[{ kind: 'autopilot_on' }]]);

      await redraw({ autopilot: true });
      await autopilot.click();
      expect(dialog.query()).toBeNull();
      expect(onFlip.mock.calls).toEqual([[{ kind: 'autopilot_on' }], [{ kind: 'autopilot_off' }]]);
      await redraw({ autopilot: false });
    }
  });

  test.each<{ how: string; meanwhile: Partial<ProjectHead>; after: string; back: Partial<ProjectHead> }>([
    { how: 'turns it on', meanwhile: { autopilot: true }, after: 'it is off again', back: { autopilot: false } },
    { how: 'finishes the project', meanwhile: { state: 'finished' }, after: 'a Reopen', back: { state: 'open' } },
    { how: 'archives the project', meanwhile: { archived: true }, after: 'a Bring back', back: { archived: false } },
  ])('the question goes once another session $how, Esc then writing nothing, and stays gone after $after', async ({ meanwhile, back }) => {
    const onFlip = flips();
    const { redraw } = await drawn({ autopilot_may_take: 1 }, onFlip);
    await autopilot.click();
    await expect.element(dialog).toBeVisible();
    await redraw(meanwhile);
    await expect.element(dialog).not.toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    await redraw(back);
    await expect.element(autopilot).toHaveAttribute('aria-checked', 'false');
    expect(dialog.query()).toBeNull();
    expect(onFlip).not.toHaveBeenCalled();
  });
});

/** The keys list over what is drawn, as the shell opens and closes it. */
function Shell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  useKeysListKey(() => setOpen(!open));
  return (
    <>
      {children}
      {open && <KeysList onClose={() => setOpen(false)} />}
    </>
  );
}

function Switch({ project, onFlip }: { project: ProjectHead; onFlip: OnFlip }) {
  return <AutopilotSwitch flip={useFlipPress(project, onFlip)} archived={false} warning={null} />;
}

test('The keys list opens over auto pilot’s dialog, and Esc closes it alone first', async () => {
  const onFlip = flips();
  const keys = page.getByTestId('shell.keys');
  await mount(
    <Shell>
      <Switch project={projectHead({ autopilot_may_take: 1 })} onFlip={onFlip} />
    </Shell>,
  );
  await autopilot.click();
  await expect.element(dialog).toBeVisible();
  await userEvent.keyboard('?');
  await expect.element(keys).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(keys).not.toBeInTheDocument();
  await expect.element(dialog).toBeVisible();
  expect(onFlip).not.toHaveBeenCalled();
  await userEvent.keyboard('{Escape}');
  await expect.element(dialog).not.toBeInTheDocument();
  expect(onFlip.mock.calls).toEqual([[{ kind: 'autopilot_on' }]]);
});
