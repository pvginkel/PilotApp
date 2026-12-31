import { readFileSync } from 'node:fs';
import type { KnipConfig } from 'knip';

/**
 * Template-owned files are listed in knip-template-ignore.json and excluded
 * from unused-export analysis. The template developer maintains that file;
 * app-specific ignores go in the config below.
 */
const templateIgnore: string[] = JSON.parse(
  readFileSync('./knip-template-ignore.json', 'utf-8'),
);

const config: KnipConfig = {
  entry: [
    'src/routes/**/*.tsx',
    'tests/**/*.spec.ts',
    'tests/support/fixtures.ts',
    'tests/support/by-hand.ts',
    'tests/tiny-app/main.tsx',
    'tests/tiny-app/vite.config.ts',
  ],
  project: [
    'src/**/*.{ts,tsx}',
    'tests/**/*.{ts,tsx}',
    'scripts/**/*.{js,cjs,ts}',
  ],
  ignore: [
    ...templateIgnore,
    'src/lib/api/generated/**',
  ],
  ignoreBinaries: [
    // generate:api:with-backend runs the repository root's regenerate-openapi.py
    'python3',
  ],
  ignoreDependencies: [
    // Template-provided dependencies used in template-owned (ignored) code
    '@radix-ui/react-dialog',
    '@radix-ui/react-dropdown-menu',
    '@radix-ui/react-popover',
    '@radix-ui/react-slot',
    'clsx',
    'lucide-react',
    'openapi-typescript',
    'postcss',
    'tailwind-merge',
    'tailwindcss',
    'ulid',
  ],
  rules: {
    files: 'error',
    dependencies: 'error',
    unlisted: 'error',
    exports: 'error',
    types: 'error',
    duplicates: 'warn',
  },
};

export default config;
