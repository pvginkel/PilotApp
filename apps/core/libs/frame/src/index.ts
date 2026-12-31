/**
 * What an app in a frame takes of the library: its connection to the shell, with the history for its router. The
 * shell takes the words from here, their version, and where an app's page is for an address of the app's.
 */

export { connectToShell, type Frame } from './connect';
export { pageAt, type AppRoutes } from './routes';
export type { Told } from './told';
export { VERSION } from './words';
export type { Arrival, FrameWords, Move, Note, Place, ShellWords, Step, Welcome } from './words';
