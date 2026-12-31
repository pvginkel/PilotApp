/**
 * The page's sign-in, which runs out every few minutes and which Core renews when the page asks it to. The page
 * asks ahead of the end, whether or not anybody uses it (`awake.ts` says when it looks), and once a call of its
 * came too late, which is then sent again.
 *
 * Everyone who waits for a renewal waits for the same one. While nobody can say whether the sign-in is still
 * good, the page asks again until somebody can: only a refusal leads to the sign-in page.
 */

import { retryDelay } from '@/lib/retry-delay';

/** What came of asking for a renewal once: when the next is due, null for never; or a refusal, or no answer. */
export type Renewal = { renewIn: number | null } | 'refused' | 'unanswered';

/** What a call's answer says of the sign-in: it has run out, the server can't check one yet, or neither. */
export type Verdict = 'run out' | 'not checked yet' | 'answered';

const pause = (milliseconds: number) => new Promise<void>((resolve) => setTimeout(resolve, milliseconds));

export class SignIn {
  /** When the next renewal is due, by the date: a clock that stands while the device sleeps would come too late. */
  private dueAt = Infinity;
  private renewals = 0;
  private underWay: Promise<boolean> | null = null;
  private readonly ask: () => Promise<Renewal>;
  private readonly leave: () => void;

  /** `ask` asks for a renewal once, and `leave` leads to the sign-in page. */
  constructor(ask: () => Promise<Renewal>, leave: () => void) {
    this.ask = ask;
    this.leave = leave;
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
    if (this.dueAt <= date) void this.renew();
  }

  /**
   * The answer to a call, which `send` sends and `verdictOf` judges. Where the sign-in had run out, the
   * call waits for a renewal and is sent once more, and where the server can't check one yet, again
   * until it can. After a refusal it is the answer that the call had.
   */
  async call<Answer>(send: () => Promise<Answer>, verdictOf: (answer: Answer) => Promise<Verdict>): Promise<Answer> {
    let renewed = false;
    for (let attempt = 1; ; ) {
      const before = this.renewals;
      const answer = await send();
      const verdict = await verdictOf(answer);
      if (verdict === 'not checked yet') {
        await pause(retryDelay(attempt++));
        continue;
      }
      if (verdict === 'answered' || renewed) return answer;
      // A renewal that came while the call was on its way is the one it needs.
      renewed = this.renewals !== before || (await this.renew());
      if (!renewed) return answer;
    }
  }

  /** Whether the sign-in is renewed, else refused. */
  private renew(): Promise<boolean> {
    this.underWay ??= this.askUntilAnswered().finally(() => {
      this.underWay = null;
    });
    return this.underWay;
  }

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
        this.renewals++;
        this.dueIn(renewal.renewIn);
        return true;
      }
      await pause(retryDelay(attempt));
    }
  }
}
