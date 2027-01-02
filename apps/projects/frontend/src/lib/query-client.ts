import { QueryClient } from '@tanstack/react-query'
import { toasts } from '@/lib/toasts'
import { parseApiError, is404Error } from '@/lib/utils/error-parsing'
import { setupQueryInstrumentation } from '@/lib/test/query-instrumentation'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (failureCount, error) => {
        // Don't retry on 404s
        if (is404Error(error)) {
          return false
        }

        // Don't retry on client errors (4xx)
        if (error instanceof Error && 'status' in error) {
          const status = (error as Error & { status: number }).status
          if (status >= 400 && status < 500) {
            return false
          }
        }

        // Retry up to 3 times for server errors and network issues
        return failureCount < 3
      },
      retryDelay: (attemptIndex) => Math.min(1000 * 2 ** attemptIndex, 30000),
      staleTime: 5 * 60 * 1000, // 5 minutes
    },
    mutations: {
      retry: false, // Don't retry mutations by default
      // Always show mutation errors to the user
      onError: (error) => toasts.showException(parseApiError(error), error)
    }
  }
})

// Setup query instrumentation in test mode
setupQueryInstrumentation(queryClient)
