/**
 * This page in an app's frame, where a link that no router took has put it: it hands its address to the page
 * around it, which goes there and puts the app back in the frame.
 */

import { connect, WindowMessenger } from 'penpal';
import type { ShellWords } from 'pilot-core-frame';

export async function leaveTheFrame(): Promise<void> {
  const shell = await connect<ShellWords>({ messenger: new WindowMessenger({ remoteWindow: window.parent }) }).promise;
  const { pathname, search, hash } = window.location;
  await shell.strayed(pathname + search + hash);
}
