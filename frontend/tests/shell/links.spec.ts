/**
 * Links in text (F91, F93) in the app: a repo to GitHub and an environment, by a name of the record's,
 * to KubeCoder's Open under the deployment's base URL, in a project's tab, the first text they show in.
 * Each is a span there that opens it, as src/components/projects/project-tab-links.browser.test.tsx
 * says, a ticket id plain text; a link is drawn as src/components/shared/linked-text.browser.test.tsx
 * says, a step button's name as steps-button.browser.test.tsx beside it. Which text links, a setting
 * unset among it, is src/lib/links.test.ts's.
 *
 * KubeCoder's address is the backend's own, so a link opened in a popup loads.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

test.describe('Links in text', () => {
  test('a repo and an environment of the record’s link in a tab by the deployment’s settings, and a click opens the environment, not the tab', { tag: ['@core', '@wire'] }, async ({
    page,
    backendUrl,
    people,
    projects,
    projectList,
    links,
  }) => {
    await links.set({ environment_link_base_url: `${backendUrl}/kubecoder` });
    const lab = { id: makeUnique('env'), name: `${makeUnique('Lab')}-1` };
    await links.environment(lab.id, lab.name);
    const me = await people.signIn();
    const onScreen = await projects.make({ name: makeUnique('On screen'), members: [me.handle!] });
    const name = `${makeUnique('Port')} to pvginkel/Example`;
    await projects.make({ name, members: [me.handle!], tasks: [{ id: 'a', title: `Restart ${lab.name}`, status: 'in_progress' }] });
    await projectList.open(onScreen);

    const tab = projectList.tab(name);
    const environment = tab.getByTestId('projects.tab.status').getByRole('link', { name: lab.name });
    const opens = `${backendUrl}/kubecoder/environments/${lab.id}/ssh/open`;
    await expect(tab.getByTestId('projects.tab.name').getByRole('link', { name: 'pvginkel/Example' })).toHaveAttribute(
      'data-href',
      'https://github.com/pvginkel/Example',
    );
    await expect(environment).toHaveAttribute('data-href', opens);

    const clicked = page.waitForEvent('popup');
    await environment.click();
    expect((await clicked).url()).toBe(opens);
    await expect(page).toHaveURL(projectAddress(onScreen));
  });
});
