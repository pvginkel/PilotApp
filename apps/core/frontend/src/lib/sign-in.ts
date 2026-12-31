/**
 * The page's sign-in, which runs out every few minutes and which Core renews when the page asks it to. The page
 * asks ahead of the end, whether or not anybody uses it (`awake.ts` says when it looks), and once a call of its
 * own or of an app's came too late, which is then sent again.
 *
 * While nobody can say whether the sign-in is still good, the page asks again until somebody can: only a refusal
 * leads to the sign-in page.
 */

import { signedInCalls, type SignedInCalls } from 'pilot-core-frame';
import { retryDelay } from 'pilot-core-frame/retry-delay';

/** What came of asking for a renewal once: when the next is due, null for never; or a refusal, or no answer. */
export type Renewal = { renewIn: number | null } | 'refused' | 'unanswered';

const pause = (milliseconds: number) => new Promise<void>((resolve) => setTimeout(resolve, milliseconds));

export class SignIn {
  /** When the next renewal is due, by the date: a clock that stands while the device sleeps would come too late. */
  private dueAt = Infinity;
  /** The page's own calls, and the renewal that they share with whoever else needs one, as an app in its frame. */
  readonly calls: SignedInCalls;
  private readonly ask: () => Promise<Renewal>;
  private readonly leave: () => void;

  /** `ask` asks for a renewal once, and `leave` leads to the sign-in page. */
  constructor(ask: () => Promise<Renewal>, leave: () => void) {
    this.ask = ask;
    this.leave = leave;
    this.calls = signedInCalls(() => this.askUntilAnswered());
  }

  /** The next renewal is due in so many seconds, or null for never; one that is due now is asked for at once. */
  dueIn(seconds: number | null): void {
    // eslint-disable-next-line no-restricted-properties -- The date, by which the sign-in runs out.
    const now = Date.now();
    this.dueAt = seconds === null ? Infinity : now + seconds * 1000;
    this.renewDueBy(now);
  }

  /** Renews the sign-in where that is due by a date, in milliseconds. */
  renewDueBy(date: number): void {
    if (this.dueAt <= date) void this.calls.renew();
  }

  /** Whether the sign-in is renewed, else refused. */
  private async askUntilAnswered(): Promise<boolean> {
    for (let attempt = 1; ; attempt++) {
      const renewal = await this.ask();
      if (renewal === 'refused') {
        // None is asked for any more while the browser is on its way, which another look would send off anew.
        this.dueAt = Infinity;
        this.leave();
        return false;
      }
      if (renewal !== 'unanswered') {
        this.dueIn(renewal.renewIn);
        return true;
      }
      await pause(retryDelay(attempt));
    }
  }
}
