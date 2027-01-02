import { useContext } from 'react'
import { ToastContext } from '@/contexts/toast-context'

export function useToast() {
  const toasts = useContext(ToastContext)
  if (!toasts) {
    throw new Error('useToast must be used within a ToastContext')
  }
  return toasts
}
