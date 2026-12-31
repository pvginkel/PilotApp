/**
 * A browser test's page before each of its files: the app's stylesheet, its theme and its size, as
 * `__root.tsx` starts them, and React's strict mode as the app runs under test. Each test starts with
 * nothing kept in the browser, on the suite's window, its motion reduced and in the light theme. It fails
 * where it asked a backend, where an error reached no one and where the console was given one. What isn't
 * the app's own of it is the library's, pilot-ui's page.ts and faults.ts.
 */

import { failOnFaults } from 'pilot-ui/testing/faults';
import { startAfresh } from 'pilot-ui/testing/page';
// Before any module of the app's, which reads the storage as it loads.
import '@/testing/empty-storage';
import '@/index.css';
import { SIZE, startLook, THEME } from '@/lib/look';

failOnFaults();
startLook();
startAfresh(() => {
  THEME.keep('system');
  SIZE.keep(null);
});
