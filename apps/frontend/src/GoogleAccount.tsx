import { useEffect, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'

interface Account {
  configured: boolean
  signed_in: boolean
  permissions: string[]
  dashboard: string
}

const notices: Record<string, string> = {
  signed_in: 'Signed in with Google.',
  connected: 'Google Health authorization saved. No records have been imported.',
  disconnected: 'Google Health access revoked. Existing local records are unchanged.',
  denied: 'Permission was not granted. You can try again when ready.',
  expired: 'The sign-in request expired. Please start again.',
  wrong_account: 'Use the Google account already linked to this local profile.',
  failed: 'Could not verify this account. Check the configured owner and Google client, then retry.',
  revoke_failed: 'Google did not confirm revocation. Retry or review your Google Account permissions.',
}

export const result = new URLSearchParams(window.location.search).get('google')

function Action({ name, children }: { name: string; children: ReactNode }) {
  return (
    <form method="post" action={'/api/v1/google/' + name}>
      <button className={name === 'login' || name === 'connect' ? 'primary' : ''}>{children}</button>
    </form>
  )
}

export function GoogleAccount({ children }: { children: ReactNode }) {
  const account = useQuery<Account>({
    queryKey: ['google-status'],
    queryFn: async ({ signal }) => {
      const response = await fetch('/api/v1/google/status', { signal, cache: 'no-store' })
      if (!response.ok) throw new Error('Session unavailable')
      return response.json()
    },
    refetchOnWindowFocus: true,
    refetchInterval: 30000,
  })

  useEffect(() => {
    if (result) window.history.replaceState(null, '', '/')
    const onShow = (event: PageTransitionEvent) => {
      if (event.persisted) window.location.reload()
    }
    window.addEventListener('pageshow', onShow)
    return () => window.removeEventListener('pageshow', onShow)
  }, [])

  if (account.isError)
    return (
      <section className="status" role="alert">
        Cannot check your Google session.
        <button onClick={() => account.refetch()}>Retry</button>
      </section>
    )
  if (account.isPending)
    return (
      <section className="status" role="status">
        Checking session…
      </section>
    )
  const { configured, dashboard, signed_in, permissions } = account.data
  const notice = result && notices[result]
  if (!configured || window.location.origin !== dashboard) {
    return (
      <section className="status">
        <h2>Set up Google sign-in</h2>
        {window.location.origin !== dashboard ? (
          <a className="underline" href={dashboard}>
            Open the registered dashboard at {dashboard}
          </a>
        ) : (
          <>
            <p>Personal records are locked. Run this command from the project folder.</p>
            <code className="break-all">python scripts/configure_google.py</code>
            <p>See docs/integrations/GOOGLE_LOGIN.md for Google Cloud setup.</p>
          </>
        )}
      </section>
    )
  }
  if (!signed_in)
    return (
      <section className="status">
        <h2>Unlock personal records</h2>
        <p>Sign in with the Google account linked to this local profile.</p>
        {notice && <p role="status">{notice}</p>}
        <Action name="login">Sign in with Google</Action>
        <p>Fitbit permissions are requested separately.</p>
      </section>
    )

  return (
    <>
      <section className="my-5">
        <div className="split">
          <div>
            <h2>Google Health · Fitbit</h2>
            <p>
              {permissions.length
                ? 'Read access granted for ' + permissions.join(' and ')
                : 'Optional read access for activity and sleep'}
            </p>
            <p>Authorization only. Automatic import is not enabled.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {permissions.length < 2 && (
              <Action name="connect">
                {permissions.length ? 'Review permissions' : 'Connect Fitbit'}
              </Action>
            )}
            {permissions.length > 0 && <Action name="disconnect">Revoke access</Action>}
            <Action name="logout">Sign out</Action>
          </div>
        </div>
        {notice && <p role="status">{notice}</p>}
      </section>
      {children}
    </>
  )
}
