/**
 * The Environments popup whole, over its screen, with what opens it and closes it again and the
 * shell's keys, on a fleet the test builds and draws anew. What it reads and writes is the test's own
 * calls, and every other one is refused with a `console.error` that names it, which fails the test.
 */

import { useEffect, useState, type ComponentProps, type ReactNode } from 'react';
import { page, type Locator } from 'vitest/browser';
import { EnvSheet } from '@/components/environments/env-popup';
import type { EnvActs } from '@/hooks/use-env-acts';
import type { EnvStarts } from '@/hooks/use-env-starts';
import type { FleetEnvironment } from '@/lib/fleet';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

const unexpected = (name: string) => (): Promise<never> => {
  console.error(`The test gave no \`${name}\``);
  return Promise.reject(new Error(name));
};

/** What the rows read and write, on the fleet as it is drawn. */
export const envActs = (environments: FleetEnvironment[], over: Partial<EnvActs> = {}): EnvActs => ({
  fleetNow: () => ({ read: true, environments }),
  warnings: unexpected('warnings'),
  send: unexpected('send'),
  rename: unexpected('rename'),
  ...over,
});

function NoCreate() {
  useEffect(() => console.error('The test gave no `create`'), []);
  return null;
}

type SheetProps = ComponentProps<typeof EnvSheet>;
/** What the popup's opener hands it. */
export type PopupFrame = Pick<SheetProps, 'onClose' | 'opener' | 'testId'>;

interface Given {
  environments: FleetEnvironment[];
  acts?: Partial<EnvActs>;
  starts?: Partial<EnvStarts>;
  /** Create's view, a component defined once. */
  create?: SheetProps['create'];
}

/** The popup on what the test gives, for one that holds its starts itself. */
export function EnvsOn({ environments, acts, starts, create = NoCreate, ...frame }: Given & PopupFrame) {
  const noStart = () => console.error('The test gave no `start`');
  return (
    <EnvSheet
      fleet={{ read: true, environments }}
      acts={envActs(environments, acts)}
      starts={{ starting: () => false, start: noStart, ...starts }}
      create={create}
      {...frame}
    />
  );
}

/** The screen the popup stands over, and the button that opens it, which keeps the focus and has it back. */
function Screen({ popup }: { popup: (frame: PopupFrame) => ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative h-window">
      <ShellKeys />
      <button type="button" onClick={() => setOpen(true)} data-testid="opener">
        Environments
      </button>
      {open && popup({ onClose: () => setOpen(false), opener: (target) => target.closest('[data-testid="opener"]') !== null, testId: 'envs' })}
    </div>
  );
}

/** The verbs of the buttons or the menu's items shown, in their order. */
const verbsOf = (buttons: Locator) =>
  buttons
    .elements()
    .filter((button) => button.getClientRects().length > 0)
    .map((button) => button.getAttribute('data-verb'));

/** The popup `popup` draws, opened, by its parts; the menu and the questions stand in the page's body. */
export async function openedPopup(popup: (frame: PopupFrame) => ReactNode, around?: Parameters<typeof mount>[1]) {
  const screen = await mount(<Screen popup={popup} />, around);
  const part = (name: string) => screen.getByTestId(`envs.${name}`);
  const menu = page.getByTestId('envs.env.menu');
  const opener = screen.getByTestId('opener');
  await opener.click();
  return {
    screen,
    /** Draws it anew, open or closed as it is. */
    redrawWith: (next: (frame: PopupFrame) => ReactNode) => screen.rerender(<Screen popup={next} />),
    opener,
    root: screen.getByTestId('envs'),
    /** Of its head: `title`, `description`, `swap`, `plus`, `help`, `close`, `exit`; of the rest: `body`, `empty`, `create` and its own. */
    part,
    /** The rows, in the list's order. */
    rows: part('env'),
    /** An environment's row. */
    env: (id: string) => {
      const row = screen.css(`[data-testid="envs.env"][data-env-id="${id}"]`);
      const own = (name: string) => row.getByTestId(`envs.env.${name}`);
      return {
        row,
        state: row.css('svg.ek-state'),
        name: own('name'),
        badge: own('badge'),
        /** The box of its buttons, collapsed while they are hidden. */
        acts: row.css('.ek-acts'),
        button: own,
        more: own('more'),
        /** The verbs of its buttons, its ⋯ left out. */
        verbs: () => verbsOf(row.css('.ek-acts button:not(.ek-more)')),
        /** The name's field while it is renamed, and the prompt under it. */
        field: own('rename'),
        prompt: own('rename.prompt'),
      };
    },
    menu,
    menuItem: (verb: string) => menu.getByTestId(`envs.env.menu.${verb}`),
    menuVerbs: () => verbsOf(menu.getByRole('menuitem')),
    /** The question of what asks first: `env.kill`, `env.menu.restart`, `create.repo`. */
    question: (of: string) => {
      const own = (name: string) => page.getByTestId(`envs.${of}.ask${name}`);
      return { root: own(''), head: own('.head'), lines: own('.line'), yes: own('.yes'), cancel: own('.cancel'), layer: own('.layer') };
    },
  };
}

/** The popup opened on what the test gives, by its parts. */
export async function envPopup(given: Given, around?: Parameters<typeof mount>[1]) {
  const on = (over: Partial<Given>) => (frame: PopupFrame) => <EnvsOn {...given} {...over} {...frame} />;
  const { redrawWith, ...parts } = await openedPopup(on({}), around);
  return {
    ...parts,
    /** Draws it anew, what changed over what it was given first: the fleet's next, for one. */
    redraw: (next: Partial<Given>) => redrawWith(on(next)),
  };
}
