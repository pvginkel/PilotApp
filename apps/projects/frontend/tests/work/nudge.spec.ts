/**
 * A run that stops halfway at its turn's end, and its nudge (F135.3, F135.6, F141.3): a work item whose
 * turn ends on a `halted:` line, as its brief asks of one that stops at the halt file — written under the
 * week's halt, the suite's backends' a cooperative stop (tests/support/backend-env-extensions.ts) — is
 * not done. It stays open, its line saying what holds it as a held start's does, "Halted at the week’s
 * limit", waiting on nobody, its tile and its session log's cue standing still, and its halt file goes at
 * its turn's end; its session log says so too, under the turn's end. Once nothing holds it, the nudge
 * carries the same run on, and it is done at that turn's end. One that a usage limit cut off while no
 * halt held waits by the clock (D381), its line and its session log saying for what: here the reset its
 * `halted:` line names. What else it waits for, and how its line and its log say each, its day with the
 * time on another than the viewer's, are src/components/timeline/work-nudge.browser.test.tsx's and
 * src/components/overlay/session-log-nudge.browser.test.tsx's; its Stop, after which nothing but its
 * Resume carries it on (W8), work-stop.browser.test.tsx's there and
 * backend/tests/services/session_start/test_session_start_stops.py's; and that one whose turn ends without
 * that line is done under a halt and a pause too, and nothing carries it on (D379, D380),
 * backend/tests/services/relay/test_relay_service_usage.py's and
 * session_start/test_session_start_resume_halted.py's.
 */

import { rawTurn, type Controller } from "../support/controller";
import { test, expect } from "../support/fixtures";
import { makeUnique } from "../support/helpers";
import type { People } from "../support/people";
import type { Projects } from "../support/projects";

const HALT_FILE = "/work/.quota-limit-halt-requested";

/** The last message of a turn that stopped halfway. */
const HALTED = "Surveyed half of them.\n\nhalted: before the second half";
/** One that a usage limit cut off, in the workflow's words, `reset` what they say of its reset. */
const cutOff = (reset: string) =>
  `Surveyed half of them.\n\nhalted: before the second half — the account's usage limit, ${reset}: You've hit your limit`;

const ZONE = "Europe/Amsterdam";
test.use({ timezoneId: ZONE });
/** A time as the page shows it on its own day. */
const clock = (at: string) =>
  new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: ZONE }).format(new Date(at));
const HOUR = 60 * 60_000;

interface Fixtures {
  people: People;
  projects: Projects;
  controller: Controller;
}

/**
 * A project, signed in as its member, and a work item running in it with its environment, its turn's
 * lines played: its conversation, which the nudge goes on.
 */
async function running({
  people,
  projects,
  controller,
}: Fixtures): Promise<{
  name: string;
  project: string;
  work: string;
  environment: string;
}> {
  const me = await people.signIn();
  const name = makeUnique("Nudge");
  const project = await projects.make({ name, members: [me.handle!] });
  const work = await projects.startWork(project, {
    title: "Surveying the stylesheets",
    brief: "Survey the stylesheets.",
    cwd: "/work/Example",
  });
  await expect
    .poll(async () => (await projects.work(project, work)).state)
    .toBe("running");
  const { id: environment } = await projects.environment(project, work);
  await controller.play(environment, "claude-1", rawTurn("turn_text"));
  return { name, project, work, environment };
}

test.describe("A run halted at its turn’s end", () => {
  test("stays open under the week’s halt, its line saying so, waiting on nobody, and its nudge carries it on once a reading lifts the halt", { tag: ['@core', '@live'] }, async ({
    people,
    projects,
    controller,
    timeline,
    sessionLog,
    projectList,
    deploymentSse,
    page,
  }) => {
    const { name, project, work, environment } = await running({
      people,
      projects,
      controller,
    });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);

    await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
    await expect
      .poll(() => controller.fileText(environment, HALT_FILE))
      .toBe("");
    await controller.finish(environment, "claude-1", "success", HALTED);

    await expect(item.work.line).toHaveAttribute("data-state", "idle");
    await expect(item.work.cue).toHaveText("Halted at the week’s limit");
    // Its nudge owed, nothing moves: no pulse, no dots (W2).
    await expect(item.work.live).toHaveCount(0);
    await expect(item.work.dots).toHaveCount(0);
    await expect(item.root).toHaveAttribute("data-state", "open");
    // Owed its nudge, it is not one to act on, which "N open above" counts.
    await expect(item.root).toHaveAttribute("data-actionable", "false");
    // W8: Stop is offered, in the head; nothing in the row.
    await expect(item.work.stop).toBeVisible();
    await expect(item.work.resume).toHaveCount(0);
    await expect(item.work.row).toHaveCount(0);
    await expect(projectList.badge(name)).toHaveCount(0);
    await expect
      .poll(() => controller.fileText(environment, HALT_FILE))
      .toBeNull();
    await item.work.sessionLog.click();
    await expect(sessionLog.tail).toHaveText(/^The turn ended · \d\d:\d\d$/);
    await expect(sessionLog.cue).toHaveText("Halted at the week’s limit");
    await expect(sessionLog.dots).toHaveCount(0);
    await page.keyboard.press("Escape");

    await controller.usage({ seven_day: 0.5, five_hour: 0.1 });

    await expect(item.work.running).toBeVisible();
    expect((await projects.item(project, work)).done).toBeNull();
    await controller.finish(environment, "claude-1");
    await expect
      .poll(async () => (await projects.item(project, work)).done?.cause)
      .toBe("turn_ended");
    await expect(item.root).toHaveAttribute("data-state", "done");
  });
});

test.describe("A run that a usage limit cut off while no halt held", () => {
  test("waits for the reset its line names, its line and its session log saying so with the time", { tag: '@live' }, async ({
    people,
    projects,
    controller,
    timeline,
    sessionLog,
    deploymentSse,
    page,
  }) => {
    const { project, work, environment } = await running({
      people,
      projects,
      controller,
    });
    // eslint-disable-next-line no-restricted-properties -- The server's clock, which the reset lies ahead of.
    const reset = new Date(Date.now() + 2 * HOUR).toISOString();
    // The page's today is the reset's day.
    await page.clock.install({ time: new Date(reset) });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);

    await controller.finish(environment, "claude-1", "success", cutOff(`resets ${reset}`));

    await expect(item.work.line).toHaveAttribute("data-state", "idle");
    await expect(item.work.cue).toHaveText(`Waiting for the usage limit’s reset · ${clock(reset)}`);
    await expect(item.root).toHaveAttribute("data-state", "open");
    await item.work.sessionLog.click();
    await expect(sessionLog.cue).toHaveText(`Waiting for the usage limit’s reset · ${clock(reset)}`);
  });
});
