/**
 * The page of the library's own suite: Tailwind, pilot-ui's stylesheet and the library's, and nothing of an app
 * but a bar as a page has one. Its theme is the light one.
 */

/// <reference types="vite/client" />
import { failOnFaults } from 'pilot-ui/testing/faults';
import { startAfresh } from 'pilot-ui/testing/page';
import './page.css';

document.documentElement.dataset.theme = 'light';
failOnFaults();
startAfresh();
