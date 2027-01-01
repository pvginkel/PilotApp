import { execSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import type { Plugin } from 'vite'

// CI's trees, the suite's and the image's build context, hold no .git: the Jenkinsfile writes the
// commit here at checkout.
const GIT_REV = path.resolve(__dirname, 'git-rev')

/**
 * Embeds the commit the page is built from as `import.meta.env.VITE_BUILD_COMMIT`, by which it knows
 * a newer build of itself (src/hooks/use-newer-version.ts): from `git-rev` where it exists, else the
 * work tree's HEAD as the dev server or the build starts. A build has it in `/version.json` too
 * (vite.config.ts), and here the dev server does.
 */
export function buildCommit(): Plugin {
  const commit = fs.existsSync(GIT_REV)
    ? fs.readFileSync(GIT_REV, 'utf8').trim()
    : execSync('git rev-parse HEAD', { cwd: __dirname, encoding: 'utf8' }).trim()
  return {
    name: 'build-commit',
    config: () => ({ define: { 'import.meta.env.VITE_BUILD_COMMIT': JSON.stringify(commit) } }),
    configureServer: ({ middlewares }) => {
      middlewares.use('/version.json', (_, response) => void response.end(JSON.stringify({ version: commit })))
    },
  }
}
