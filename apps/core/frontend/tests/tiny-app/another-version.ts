/** An app that was built with another version of Core's library than the shell, which a test has the tiny app be. */

import { connect, WindowMessenger } from 'penpal';
import { VERSION, type ShellWords } from 'pilot-core-frame';

/** Says the first word of a frame as such an app does, with its own version, and draws nothing before the answer. */
export async function sayAnotherVersion(): Promise<void> {
  const shell = await connect<ShellWords>({ messenger: new WindowMessenger({ remoteWindow: window.parent }) }).promise;
  await shell.connect(VERSION + 1);
}
