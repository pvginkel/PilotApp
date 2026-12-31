// Starts the shell with a Core and the tests' tiny app (tests/support/by-hand.ts), which Vite reads for Node.
import { resolve } from 'node:path';
import { runnerImport } from 'vite';

const alias = { '@': resolve(import.meta.dirname, '../src') };
const { module } = await runnerImport('./tests/support/by-hand.ts', { configFile: false, resolve: { alias } });
await module.standByHand();
