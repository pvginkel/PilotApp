import { createBrowserHistory, createRouter, RouterProvider } from '@tanstack/react-router'

// Import the generated route tree
import { routeTree } from './routeTree.gen'
import { appHistory } from '@/lib/app-history'
import { isTestMode } from '@/lib/config/test-mode'
import { setupRouterInstrumentation } from '@/lib/test/router-instrumentation'
import { CorrelationProvider } from '@/contexts/correlation-context'

// The browser holds no state for an address typed into the open page: the app's entries and the one the page loaded at all
// hold one.
const history = appHistory(createBrowserHistory(), () => window.history.state === null)

// Create a new router instance
const router = createRouter({ routeTree, history })

// Setup router instrumentation in test mode
if (isTestMode()) {
  setupRouterInstrumentation(router);
}

// Register the router instance for type safety
declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}

function App() {
  return (
    <CorrelationProvider>
      <RouterProvider router={router} />
    </CorrelationProvider>
  )
}

export default App
