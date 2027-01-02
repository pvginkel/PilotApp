/**
 * The app's toasts, which the shell draws over its page and the app's (src/lib/toasts.ts): what the server refuses in the
 * API's words, with the error's detail to copy, which a worker's Core, on a local stage, lets a page show. That one copied
 * thing's toast takes the place of the last's is tests/timeline/copy.spec.ts's, and how a toast looks and what its copy
 * button copies pilot-ui's.
 */

import { allowClipboard, copied } from '../support/clipboard';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { makeUnique } from '../support/helpers';

test('a write that the server refuses is a toast in the API’s words, with the error’s detail to copy, and the app draws none itself', { tag: ['@core', '@wire'] }, async ({
  context,
  page,
  people,
  projects,
  projectHead,
  around,
}) => {
  await allowClipboard(context);
  const me = await people.signIn();
  const name = makeUnique('Refused');
  const id = await projects.make({ name, members: [me.handle!] });
  await projectHead.open(id);
  await projectHead.choose('finish');
  await projects.transition(id, 'finished');
  await projectHead.dialog('finish').confirm.click();

  const words = `Cannot finish ${name} because it is finished already`;
  await expect(around.toasts).toContainText([words]);
  await expect(around.toasts).toHaveAttribute('data-toast-level', 'error');
  await expect(page.getByTestId('app-shell.toast.item')).toHaveCount(0);
  await around.toasts.getByTestId('app-shell.toast.copy-button').click();
  await expect.poll(() => copied(topPage(page))).toMatch(new RegExp(`^\\[ERROR\\] ${words}\\n\\n--- Diagnostics ---\\nHTTP 409\\n`));
});
