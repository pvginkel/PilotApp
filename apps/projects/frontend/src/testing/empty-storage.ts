/**
 * Empties the browser's storage as a test file loads, before the app's modules: the files of a run
 * share a browser, and what the last test of one left there, a theme or a width, a module of the next
 * would read as it loads and hold for the whole file.
 */

localStorage.clear();
sessionStorage.clear();
