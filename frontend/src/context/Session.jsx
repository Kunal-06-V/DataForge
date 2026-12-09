import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { get, post, refreshSession, workspacePath } from '../services/api'
import { Toast } from '../components/UI'

const Context = createContext(null)

export function SessionProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)
  const [workspaces, setWorkspaces] = useState(null)
  const [workspaceError, setWorkspaceError] = useState(null)
  const [selected, setSelected] = useState(() => localStorage.getItem('dataforge-workspace'))
  const [message, setMessage] = useState('')
  const dismiss = useCallback(() => setMessage(''), [])

  useEffect(() => {
    const receive = event => {
      if (!event.detail) setWorkspaces(null)
      setUser(event.detail)
    }
    window.addEventListener('dataforge:session', receive)
    refreshSession().catch(() => {}).finally(() => setLoading(false))
    return () => window.removeEventListener('dataforge:session', receive)
  }, [])

  const reload = useCallback(async () => {
    setWorkspaceError(null)
    try { setWorkspaces(await get('/workspaces')) } catch (error) { setWorkspaceError(error) }
  }, [])

  const signedIn = Boolean(user)
  useEffect(() => { if (signedIn) reload() }, [signedIn, reload])

  function select(id) {
    localStorage.setItem('dataforge-workspace', id)
    setSelected(id)
  }

  async function createWorkspace(name) {
    const created = await post('/workspaces', { name })
    setWorkspaces(items => [...(items || []), created])
    select(created.id)
    setMessage('Workspace created')
    return created
  }

  const workspace = workspaces?.find(item => item.id === selected) ?? workspaces?.[0]
  const privileges = { Viewer: 1, Analyst: 2, 'Data Engineer': 3, Admin: 4, Owner: 5 }
  const can = role => Boolean(workspace && privileges[workspace.role] >= privileges[role])
  const path = suffix => workspacePath(workspace.id, suffix)

  return <Context.Provider value={{ user, setUser, loading, workspaces, workspace, select, createWorkspace,
    reload, workspaceError, can, path, notify: setMessage }}>
    {children}<Toast message={message} dismiss={dismiss} />
  </Context.Provider>
}

export function useSession() {
  return useContext(Context)
}
