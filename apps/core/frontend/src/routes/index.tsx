/**
 * Home page: a placeholder for the app's first route.
 * Generated once and app-owned. Replace it with the app's own page, or with a
 * redirect to it. Without any route besides the root, the router's types
 * collapse to `never` and `tsc` fails.
 */

import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/')({
  component: HomePage,
})

function HomePage() {
  return (
    <div className="p-6" data-testid="home.page">
      <h1 className="text-2xl font-semibold">Core</h1>
    </div>
  )
}
