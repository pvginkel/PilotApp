/**
 * What each file of the tooling's tests starts with (vitest.config.ts's `tooling`): none of the
 * settings of the run around it. The tooling reads its own from the environment, where a gate, a CI's
 * run and a person's shell each have some, and a test would take them for the ones it gives: list its
 * invented reds among the gate's, or start a preview of a build that is not there.
 */

const SETTINGS = /^(?:DEV_|PLAYWRIGHT_|TEST_SUITE_LOCK_|CI$|INCLUDE_SLOW_TESTS$)/;

for (const name of Object.keys(process.env)) {
  if (SETTINGS.test(name)) delete process.env[name];
}
