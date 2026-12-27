/**
 * Links in a project's tab (F91, F93), an <a> itself: a repo and an environment, by a name of the
 * record's or by its id's form, are each a span that opens it on a click and on Enter, the tab around it
 * not opened; a ticket id is plain text, and the tab names no ticket of its own. Which text links is
 * src/lib/links.test.ts's; that the settings and the environments are the deployment's own,
 * tests/shell/links.spec.ts's.
 */

import { useLocation } from '@tanstack/react-router';
import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { ProjectTile } from '@/components/projects/project-tab';
import type { ProjectTab } from '@/hooks/use-projects';
import { linker } from '@/lib/links';
import { mount } from '@/testing/mount';

const ENVIRONMENT_ID = 'pvginkel-example-1a2b3c';
const KUBECODER = 'https://kubecoder.example.com/environments';
/** The address the page stands at, another project's. */
const ON_SCREEN = '/projects/on-screen';

const LINK = linker({
  ticket_id_pattern: '[A-Z]+-\\d+',
  ticket_url_template: 'https://tracker.example.com/issue/{id}',
  environment_link_base_url: 'https://kubecoder.example.com',
  environments: [{ id: 'env-1', name: 'Lab-1' }],
});

const Address = () => <output data-testid="address">{useLocation().pathname}</output>;

/** The tab of a project with a ticket, `doing` its step in progress, off the screen shown. */
async function tabOf(name: string, doing: string) {
  const project: ProjectTab = {
    id: 'camping',
    address: 'camping',
    name,
    ticket: 'PL-7',
    state: 'open',
    status: 'running',
    member: true,
    finished_at: null,
    badge: { count: 0, urgent: false, folded: 0 },
    progress: { done: 0, total: 1, in_progress: [doing] },
  };
  const screen = await mount(
    <>
      <Address />
      <nav className="tabs">
        <ProjectTile project={project} onScreen={false} icon={null} />
      </nav>
    </>,
    { at: ON_SCREEN, link: LINK },
  );
  return {
    tab: screen.getByTestId('projects.tab'),
    name: screen.getByTestId('projects.tab.name'),
    status: screen.getByTestId('projects.tab.status'),
    ticket: screen.getByTestId('projects.tab.ticket'),
    address: screen.getByTestId('address'),
  };
}

describe('Links in a project’s tab', () => {
  test('a repo and an environment link, each a span that opens it on a click and on Enter, not the tab around it, which names no ticket', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null);
    const title = `Restart Lab-1 and ${ENVIRONMENT_ID}`;
    const { tab, name, status, ticket, address } = await tabOf('Port to pvginkel/Example', title);
    const environment = status.getByRole('link', { name: 'Lab-1' });
    const byId = status.getByRole('link', { name: ENVIRONMENT_ID });
    await expect.element(name.getByRole('link', { name: 'pvginkel/Example' })).toHaveAttribute('data-href', 'https://github.com/pvginkel/Example');
    await expect.element(environment).toHaveAttribute('data-href', `${KUBECODER}/env-1/ssh/open`);
    await expect.element(byId).toHaveAttribute('data-href', `${KUBECODER}/${ENVIRONMENT_ID}/ssh/open`);
    await expect.element(status).toHaveTextContent(title);
    expect(ticket.query()).toBeNull();

    // A click opens the environment, and not the tab around it.
    await environment.click();
    expect(open.mock.calls).toEqual([[`${KUBECODER}/env-1/ssh/open`, '_blank', 'noreferrer']]);
    await expect.element(address).toHaveTextContent(ON_SCREEN);

    // Enter on a focused one opens it too.
    (byId.element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    expect(open.mock.calls.slice(1)).toEqual([[`${KUBECODER}/${ENVIRONMENT_ID}/ssh/open`, '_blank', 'noreferrer']]);
    await expect.element(address).toHaveTextContent(ON_SCREEN);

    // The tab around them does open its project.
    await tab.click({ position: { x: 4, y: 4 } });
    await expect.element(address).toHaveTextContent('/projects/camping');
  });

  test('a ticket id is plain text, in its name and its status line, a repo linking still', async () => {
    const title = 'Close PL-9 on pvginkel/Example';
    const { name, status } = await tabOf('Port for PL-8', title);
    await expect.element(name).toHaveTextContent('Port for PL-8');
    await expect.element(status).toHaveTextContent(title);
    await expect.element(status.getByRole('link', { name: 'pvginkel/Example' })).toBeVisible();
    for (const part of [name, status]) expect(part.getByRole('link', { name: /PL-/ }).query()).toBeNull();
  });
});
