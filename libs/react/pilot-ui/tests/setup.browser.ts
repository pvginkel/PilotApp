/** The page of the library's own suite: a bare one, with nothing of an app. */

import { failOnFaults } from '../src/testing/faults';
import { startAfresh } from '../src/testing/page';

failOnFaults();
startAfresh();
