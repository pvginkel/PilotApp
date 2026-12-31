/**
 * The page of the library's own suite: Tailwind and the library's stylesheet, and nothing of an app. Its theme
 * is the system's, live, as a page's is where the person picked none: a test asks for dark by the scheme.
 */

/// <reference types="vite/client" />
import { startTheme } from '../src/page-theme';
import { failOnFaults } from '../src/testing/faults';
import { startAfresh } from '../src/testing/page';
import { zoomPage } from '../src/zoom';
import './page.css';

startTheme({ read: () => 'system', onChange: () => () => {} });
failOnFaults();
startAfresh(() => zoomPage(1));
