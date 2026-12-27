/**
 * The run's seed database is analysed once it is loaded (tests/support/global-setup.ts), so that a
 * database cloned from it, a worker's or a spec's own, has PostgreSQL's statistics from its first
 * query on. They are read on a table of fewer than 50 rows: PostgreSQL analyses a table by itself
 * only past 50 changed rows, so a smaller one's are the setup's, however long the run has lasted.
 * No browser and no worker's services: the plain test of @playwright/test, so that the worker
 * starts none.
 */

import { expect, test } from '@playwright/test';
import { cloneSeed, dropDatabase, queryDatabase, RUN_PREFIX_VARIABLE } from '../support/helpers/pg-admin';

test('a clone of the seed has the statistics of a table too small for PostgreSQL to analyse by itself', { tag: '@harness' }, async () => {
  const database = await cloneSeed(process.env[RUN_PREFIX_VARIABLE]!, `statistics${test.info().parallelIndex}`);

  try {
    const [{ count }] = await queryDatabase<{ count: number }>(database, 'SELECT count(*)::int AS count FROM project_members');
    expect(count).toBeGreaterThan(0);
    expect(count).toBeLessThan(50);

    const statistics = await queryDatabase<{ attname: string }>(
      database,
      "SELECT attname FROM pg_stats WHERE schemaname = 'public' AND tablename = $1",
      ['project_members']
    );
    expect(statistics.map(row => row.attname)).toContain('project_id');
  } finally {
    await dropDatabase(database);
  }
});
