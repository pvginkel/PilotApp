/**
 * What an app in a frame takes of the library: its connection to the shell, with the history for its router. The
 * shell takes the words from here, their version, which addresses are an app's and where its page is for one, and
 * how a router leaves an address as it was written. For its own page it takes what a frame has too: the channels, the
 * times of the calls, and one thing that is told again and again.
 */

export { keptAsWritten } from './as-written';
export { channelsBy, type Channels, type Listening } from './channels';
export { connectToShell, type Frame } from './connect';
export { isUnder, pageAt, type AppRoutes } from './routes';
export { callTimes } from './slow-calls';
export { told, type Told } from './told';
export { VERSION } from './words';
export type { Arrival, ChannelEvent, FrameWords, Link, Move, Note, Place, ShellWords, Step, Way, Welcome } from './words';
