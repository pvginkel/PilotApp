/**
 * What an app in a frame takes of the library: its connection to the shell, with the history for its router. The
 * shell takes the words from here, and their version.
 */

export { connectToShell, type Frame } from './connect';
export { VERSION } from './words';
export type { Arrival, FrameWords, Move, Note, Place, ShellWords, Step, Welcome } from './words';
