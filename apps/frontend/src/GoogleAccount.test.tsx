import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, expect, it, vi } from 'vitest'

afterEach(() => vi.unstubAllGlobals())

async function accountMarkup(state: 'signed in' | 'expired' | 'unavailable') {
  const dashboard = 'http://localhost'
  vi.stubGlobal('window', { location: { origin: dashboard, search: '' } })
  const { GoogleAccount } = await import('./GoogleAccount')
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
  const queryKey = ['google-status']
  cache.setQueryData(queryKey, { dashboard, configured: true, signed_in: true, permissions: [] })
  if (state === 'expired') {
    cache.setQueryData(queryKey, { dashboard, configured: true, signed_in: false, permissions: [] })
  }
  if (state === 'unavailable') {
    // A failed status refresh can coexist with the last successful response.
    await cache.prefetchQuery({ queryKey, queryFn: async () => { throw new Error('offline') } })
  }
  return renderToStaticMarkup(
    <QueryClientProvider client={cache}>
      <GoogleAccount><div>Fictional private meal</div></GoogleAccount>
    </QueryClientProvider>,
  )
}

it('renders personal meal content only while signed in', async () => {
  expect(await accountMarkup('signed in')).toContain('Fictional private meal')
  const expired = await accountMarkup('expired')
  expect(expired).toContain('Sign in with Google')
  expect(expired).not.toContain('Fictional private meal')
})

it('offers a retry and hides private content when a session refresh fails', async () => {
  const html = await accountMarkup('unavailable')
  expect(html).toContain('Cannot check your Google session')
  expect(html).toContain('Retry')
  expect(html).not.toContain('Fictional private meal')
})
