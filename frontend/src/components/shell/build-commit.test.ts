/** The commit the page is built from, as the build embeds it (vite-build-commit.ts) for the profile menu's foot: CI's tree has no .git, and the Jenkinsfile writes it to git-rev. */

import { execSync } from 'node:child_process';
import fs from 'node:fs';
import { expect, test } from 'vitest';
import { buildCommit } from '../../../vite-build-commit';

test('The build embeds the commit the tree stands on', () => {
  const written = new URL('../../../git-rev', import.meta.url);
  const commit = (fs.existsSync(written) ? fs.readFileSync(written, 'utf8') : execSync('git rev-parse HEAD', { encoding: 'utf8' })).trim();
  const config = buildCommit().config as () => unknown;
  expect(config()).toEqual({ define: { 'import.meta.env.VITE_BUILD_COMMIT': JSON.stringify(commit) } });
});
