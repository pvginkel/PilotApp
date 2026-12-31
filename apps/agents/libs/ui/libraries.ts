import { execFileSync } from 'node:child_process';

/**
 * Brings in the repository's libraries as they stand now. package.json runs this file before each script that
 * reads one. What does it is pilot-ui's, read from the copy in node_modules that it replaces, so here is what
 * brings the first copy that has it: an install, where there is none yet, or one that this can't be read from.
 */

function install(library: string): void {
  console.log('Installing, since no copy of pilot-ui is here yet that brings in the libraries');
  execFileSync('pnpm', ['install', '--frozen-lockfile', '--config.confirmModulesPurge=false'], { cwd: library, stdio: 'inherit' });
}

const { bringLibraries = install } = await import('pilot-ui/libraries').catch(() => ({ bringLibraries: undefined }));
bringLibraries(import.meta.dirname);
