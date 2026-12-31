import type { KnipConfig } from 'knip';

/** What an app takes, package.json's `exports`, are the entries, so what of them nothing here uses is no fault. */
const config: KnipConfig = {
  project: ['{src,tests}/**/*.{ts,tsx}', '*.ts'],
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
