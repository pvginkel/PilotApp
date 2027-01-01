import { RouterProvider, type RegisteredRouter } from '@tanstack/react-router'
import { CorrelationProvider } from '@/contexts/correlation-context'

function App({ router }: { router: RegisteredRouter }) {
  return (
    <CorrelationProvider>
      <RouterProvider router={router} />
    </CorrelationProvider>
  )
}

export default App
