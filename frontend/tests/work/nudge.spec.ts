/**
 * A run that stops halfway at its turn's end, and its nudge (F135.3, F135.6, F141.3): a work item whose
 * turn ends on a `halted:` line, as its brief asks of one that stops at the halt file — written under the
 * week's halt, the suite's backends' a cooperative stop (tests/support/backend-env-extensions.ts), or its
 * project's pause — is not done. It stays open, its line saying what holds it as a held start's does,
 * "Halted at the week’s limit" or "Paused", waiting on nobody, its tile and its session log's cue
 * standing still, and its halt file goes at its turn's end; its session log says so too, under the
 * turn's end. Once nothing holds it, the nudge carries the same run on, and it is done at that turn's
 * end. It offers Stop, which leaves it stopped, not done, its nudge owed no more, so that nothing
 * carries it on but its Resume (W8). One whose turn ends without that line is done then, under a halt
 * and a pause too, and nothing carries it on (D379, D380). One that a usage limit cut off while no
 * halt held waits by the clock, its line and its session log saying for what: the reset its `halted:`
 * line names, or its next try, an hour after its turn's end, where that names none; the time alone on
 * the viewer's today, its day with it on another (D381).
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
/** A time as the page shows it on its own day, and on another. */
const clock = (at: string) =>
  new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: ZONE }).format(new Date(at));
const dated = (at: string) =>
  new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: ZONE }).format(
    new Date(at),
  );
const HOUR = 60 * 60_000;
const DAY = 24 * HOUR;
/** The narrowest phone the app is drawn for. */
const NARROW = { width: 360, height: 780 };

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
  test("stays open under the week’s halt, its line saying so, waiting on nobody, and its nudge carries it on once a reading lifts the halt", { tag: '@core' }, async ({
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

  test("offers Stop, which leaves it stopped, not done, its nudge owed no more: the halt lifted, the nudge carries another on and not this one, and its Resume does", async ({
    people,
    projects,
    controller,
    timeline,
    deploymentSse,
  }) => {
    const { project, work, environment } = await running({
      people,
      projects,
      controller,
    });
    const other = await projects.startWork(project, {
      title: "Surveying the scripts",
      brief: "Survey the scripts.",
      cwd: "/work/Example",
    });
    await expect
      .poll(async () => (await projects.work(project, other)).state)
      .toBe("running");
    const { id: otherEnvironment } = await projects.environment(project, other);
    await controller.play(otherEnvironment, "claude-1", rawTurn("turn_text"));
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    const carried = timeline.item(other).work;

    await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
    for (const each of [environment, otherEnvironment]) {
      await expect.poll(() => controller.fileText(each, HALT_FILE)).toBe("");
      await controller.finish(each, "claude-1", "success", HALTED);
    }
    await expect(item.cue).toHaveText("Halted at the week’s limit");
    await expect(carried.cue).toHaveText("Halted at the week’s limit");

    await item.stop.click();
    // Its turn ended already: the act's words do not say that it ends where it is.
    await expect(item.stopAsk.yes).toHaveAttribute("title", "Stop the session: Resume sends it on");
    await item.stopAsk.yes.click();
    await expect(item.line).toHaveAttribute("data-state", "stopped");
    await expect(item.line).toHaveText(/^Stopped · \d\d:\d\d$/);
    await expect(item.resume).toBeVisible();
    await expect(item.stop).toHaveCount(0);
    const stopped = await projects.work(project, work);
    expect(stopped.nudge_owed).toBe(false);
    expect((await projects.item(project, work)).done).toBeNull();

    // The nudges owed go out in one run: the other is carried on, and this one stays stopped.
    await controller.usage({ seven_day: 0.5, five_hour: 0.1 });
    await expect(carried.running).toBeVisible();
    expect((await projects.work(project, work)).state).toBe("stopped");
    await expect(item.line).toHaveAttribute("data-state", "stopped");

    await item.resume.click();
    await expect(item.running).toBeVisible();
  });

  test("stays open under its project’s pause, its line “Paused”, and is nudged at the resume", async ({
    people,
    projects,
    controller,
    timeline,
    deploymentSse,
  }) => {
    const { project, work, environment } = await running({
      people,
      projects,
      controller,
    });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;

    await projects.transition(project, "paused");
    await expect
      .poll(() => controller.fileText(environment, HALT_FILE))
      .toBe("");
    await controller.finish(environment, "claude-1", "success", HALTED);

    await expect(item.line).toHaveAttribute("data-state", "idle");
    await expect(item.cue).toHaveText("Paused");

    await projects.transition(project, "resumed");

    await expect(item.running).toBeVisible();
    expect((await projects.item(project, work)).done).toBeNull();
  });
});

test.describe("A run that a usage limit cut off while no halt held", () => {
  test("waits for the reset its line names, its line and its session log saying so with the time, its day with it until that day has come", async ({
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
    // The page's today is the day before the reset's.
    await page.clock.install({ time: new Date(Date.parse(reset) - DAY) });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);

    await controller.finish(environment, "claude-1", "success", cutOff(`resets ${reset}`));

    await expect(item.work.line).toHaveAttribute("data-state", "idle");
    await expect(item.work.cue).toHaveText(`Waiting for the usage limit’s reset · ${dated(reset)}`);
    // As under a halt: open, nothing moving, not one to act on, Stop alone offered.
    await expect(item.root).toHaveAttribute("data-state", "open");
    await expect(item.root).toHaveAttribute("data-actionable", "false");
    await expect(item.work.live).toHaveCount(0);
    await expect(item.work.dots).toHaveCount(0);
    await expect(item.work.stop).toBeVisible();
    await expect(item.work.row).toHaveCount(0);
    await item.work.sessionLog.click();
    await expect(sessionLog.tail).toHaveText(/^The turn ended · \d\d:\d\d$/);
    await expect(sessionLog.cue).toHaveText(`Waiting for the usage limit’s reset · ${dated(reset)}`);
    await expect(sessionLog.dots).toHaveCount(0);

    // The page left open into the reset's day.
    await page.clock.fastForward(DAY);
    await expect(sessionLog.cue).toHaveText(`Waiting for the usage limit’s reset · ${clock(reset)}`);
    await page.keyboard.press("Escape");
    await expect(item.work.cue).toHaveText(`Waiting for the usage limit’s reset · ${clock(reset)}`);
  });

  test("waits for its next try where its line names no reset, its line saying when, whole on a narrow phone too, and “Paused” while its project is", async ({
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
    await controller.finish(environment, "claude-1", "success", cutOff("no reset time read"));
    await expect
      .poll(async () => (await projects.work(project, work)).limit_wait?.kind)
      .toBe("retry");
    const { at } = (await projects.work(project, work)).limit_wait!;
    await page.clock.install({ time: new Date(at) });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await expect(item.cue).toHaveText(`Waiting for a usage limit · tries again at ${clock(at)}`);

    await projects.transition(project, "paused");
    await expect(item.cue).toHaveText("Paused");
    await projects.transition(project, "resumed");
    await expect(item.cue).toHaveText(`Waiting for a usage limit · tries again at ${clock(at)}`);

    await item.sessionLog.click();
    await expect(sessionLog.cue).toHaveText(`Waiting for a usage limit · tries again at ${clock(at)}`);
    await page.keyboard.press("Escape");

    // The longest of the lines, on another day than the page's: the time stands inside its line.
    await page.clock.setSystemTime(Date.parse(at) - DAY);
    await page.setViewportSize(NARROW);
    await timeline.open(project);
    await expect(item.cue).toHaveText(`Waiting for a usage limit · tries again at ${dated(at)}`);
    const line = (await item.line.boundingBox())!;
    const time = (await item.cue.locator("time").boundingBox())!;
    expect(time.x + time.width).toBeLessThanOrEqual(line.x + line.width);
    expect(time.y + time.height).toBeLessThanOrEqual(line.y + line.height);
  });

  test("reads that it waits for its nudge where its line names no limit, its nudge’s own turn having ended on it again", async ({
    people,
    projects,
    controller,
    timeline,
    sessionLog,
    deploymentSse,
  }) => {
    const { project, work, environment } = await running({
      people,
      projects,
      controller,
    });
    await sessionLog.open(project, work);
    await deploymentSse.ensureConnected();
    await expect(sessionLog.sent).toHaveCount(1);

    // Nothing holds: its nudge goes at once, and its turn ends the same way.
    await controller.finish(environment, "claude-1", "success", HALTED);
    await expect(sessionLog.sent).toHaveCount(2);
    await expect
      .poll(async () => (await projects.work(project, work)).state)
      .toBe("running");
    await controller.finish(environment, "claude-1", "success", HALTED);

    await expect(sessionLog.tail).toHaveText(/^The turn ended · \d\d:\d\d$/);
    await expect(sessionLog.cue).toHaveText("Waiting for its nudge");
    await timeline.open(project);
    await expect(timeline.item(work).work.cue).toHaveText("Waiting for its nudge");
  });
});

test.describe("A run that finished", () => {
  for (const held of ["the week’s halt", "its project’s pause"] as const) {
    test(`is done at its turn’s end under ${held}, and nothing carries it on once that lifts`, async ({
      people,
      projects,
      controller,
      timeline,
      deploymentSse,
    }) => {
      const { project, work, environment } = await running({
        people,
        projects,
        controller,
      });
      await timeline.open(project);
      await deploymentSse.ensureConnected();
      const item = timeline.item(work);
      const halted = held === "the week’s halt";

      if (halted) await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
      else await projects.transition(project, "paused");
      await expect
        .poll(() => controller.fileText(environment, HALT_FILE))
        .toBe("");
      await controller.finish(environment, "claude-1", "success", "Surveyed all of them.");

      await expect(item.root).toHaveAttribute("data-state", "done");
      expect((await projects.item(project, work)).done?.cause).toBe("turn_ended");
      await expect
        .poll(() => controller.fileText(environment, HALT_FILE))
        .toBeNull();

      // What was placed after it goes on at the lift, and this one stays as it ended.
      const next = await projects.startWork(project, {
        title: "Surveying the scripts",
        brief: "Survey the scripts.",
        cwd: "/work/Example",
      });
      await expect(timeline.item(next).work.line).toHaveAttribute("data-state", "held");
      if (halted) await controller.usage({ seven_day: 0.5, five_hour: 0.1 });
      else await projects.transition(project, "resumed");
      await expect(timeline.item(next).work.running).toBeVisible();
      const finished = await projects.work(project, work);
      expect([finished.state, finished.nudge_owed]).toEqual(["idle", false]);
    });
  }
});
