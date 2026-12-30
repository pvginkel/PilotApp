/**
 * Pilot's warnings in the Environments popup's questions (F177.9, F177.13), said before KubeCoder's
 * text: on an environment where a work item's turn is running, Stop asks first too, its line adding
 * that it breaks the run; on one a work item is bound to between its turns, Reset and Delete add its
 * line, and Stop, Kill and Restart ask as KubeCoder's do, Stop asking nothing. That they are read
 * from Pilot's record as the question opens is tests/chats/popup-warnings.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import type { EnvActs } from '@/hooks/use-env-acts';
import { warningLines } from '@/lib/env-warnings';
import { labelOf } from '@/lib/fleet';
import { textsOf } from 'pilot-ui/testing/boxes';
import { envPopup } from '@/testing/env-popup';
import { environment } from '@/testing/fleet';

const TITLE = 'Moving the shed sensors';
const TEXTS = {
  kill: "The pod is force-removed at zero grace to recover a stuck environment. The environment's storage, its address and its DNS name are kept, and it can be started again.",
  restart:
    'The pod is recreated against the on-disk configuration, so running sessions and tool-container state go with it. A configuration the controller refuses is reported without touching the running environment.',
  reset:
    "This wipes the environment's storage — /work, the persistent home folders and the services' data — then rebuilds it from the repository's manifest and brings it back up. The environment keeps its id, its address and its DNS name.",
  delete: "This removes the pod, the environment's storage, its load-balancer address and its .home DNS name. The shared home folder is kept.",
};
const RUNNING = `lab-1 is running the work item “${TITLE}”.`;
const BREAKS = 'Stopping it breaks that run.';
const HOLDS = `lab-1 holds the work item “${TITLE}”; its next turn resumes there.`;

type Verb = 'stop' | 'kill' | 'restart' | 'reset' | 'delete';

/** The popup on an environment of Pilot's record: the work items that run there, and those bound there between their turns. */
async function warned(record: { running?: string[]; waiting?: string[] }) {
  const lab = environment('lab-1');
  const warnings: EnvActs['warnings'] = (verb, now) => Promise.resolve(warningLines(verb, labelOf(now), { running: [], waiting: [], store: false, ...record }));
  const send = vi.fn(() => Promise.resolve(null));
  const popup = await envPopup({ environments: [lab], acts: { warnings, send } });
  const { row, button, more } = popup.env('lab-1');
  const inRow = (verb: Verb) => verb === 'stop' || verb === 'kill';
  const question = (verb: Verb) => popup.question(inRow(verb) ? `env.${verb}` : `env.menu.${verb}`);
  const press = async (verb: Verb) => {
    await row.hover();
    if (inRow(verb)) {
      await button(verb).click();
      return;
    }
    await more.click();
    await popup.menuItem(verb).click();
  };
  return {
    ...popup,
    lab,
    send,
    button,
    question,
    press,
    /** `verb` pressed asks "<Verb> <name>?" with `lines` under it, its act in the danger's colour; Cancel drops it. */
    expectAsks: async (verb: Verb, lines: string[]) => {
      await press(verb);
      const [ask, word] = [question(verb), verb[0].toUpperCase() + verb.slice(1)];
      await expect.element(ask.head).toHaveTextContent(`${word} lab-1?`);
      expect(textsOf(ask.lines)).toEqual(lines);
      await expect.element(ask.yes).toHaveTextContent(word);
      await expect.element(ask.yes).toHaveClass('btn-danger');
      await expect.element(ask.cancel).toHaveFocus();
      await ask.cancel.click();
      await expect.element(ask.root).not.toBeInTheDocument();
    },
  };
}

test('a work item’s turn running there: Stop, Restart and Delete ask first, its line before KubeCoder’s text, Stop’s adding that it breaks the run; Stop’s act stops it', async () => {
  const { lab, send, button, question, press, expectAsks } = await warned({ running: [TITLE] });
  const [stop, ask] = [button('stop'), question('stop')];

  await press('stop');
  await expect.element(ask.root).toHaveAttribute('role', 'dialog');
  await expect.element(ask.yes).toHaveAttribute('title', 'Stop lab-1');
  await expect.element(stop).toHaveClass('asking');
  await ask.cancel.click();
  await expectAsks('stop', [RUNNING, BREAKS]);
  await expect.element(stop).toHaveFocus();
  await expectAsks('restart', [RUNNING, TEXTS.restart]);
  await expectAsks('delete', [RUNNING, TEXTS.delete]);
  expect(send).not.toHaveBeenCalled();

  await press('stop');
  expect(textsOf(ask.lines)).toEqual([RUNNING, BREAKS]);
  await ask.yes.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  expect(send.mock.calls).toEqual([['stop', lab]]);
});

test('a work item bound there between its turns: Reset and Delete add its line; Kill and Restart ask as KubeCoder’s do, and Stop asks nothing', async () => {
  const { lab, send, question, press, expectAsks, redraw } = await warned({ waiting: [TITLE] });

  await expectAsks('delete', [HOLDS, TEXTS.delete]);
  await expectAsks('restart', [TEXTS.restart]);
  await press('stop');
  await expect.poll(() => send.mock.calls).toEqual([['stop', lab]]);
  expect(question('stop').root.query()).toBeNull();

  await redraw({ environments: [environment('lab-1', { status: 'stopped', mode: 'recovery' })] });
  await expectAsks('reset', [HOLDS, TEXTS.reset]);
  await redraw({ environments: [environment('lab-1', { status: 'starting' })] });
  await expectAsks('kill', [TEXTS.kill]);
  expect(send).toHaveBeenCalledTimes(1);
});
