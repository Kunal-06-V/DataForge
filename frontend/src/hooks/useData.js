import { useCallback, useEffect, useState } from 'react'
import { get } from '../services/api'

export function useData(path, params, poll = 0) {
  const [revision, setRevision] = useState(0)
  const [state, setState] = useState({ data: null, error: null, loading: Boolean(path) })
  const query = JSON.stringify(params || {})
  const reload = useCallback(() => setRevision(value => value + 1), [])
  useEffect(() => {
    const controller = new AbortController()
    if (!path) {
      setState({ data: null, error: null, loading: false })
      return () => controller.abort()
    }
    setState({ data: null, error: null, loading: true })
    let timeout
    const fetch = async () => {
      try {
        const data = await get(path, JSON.parse(query), controller.signal)
        if (!controller.signal.aborted) setState({ data, error: null, loading: false })
      } catch (error) {
        if (!controller.signal.aborted) setState(previous => ({ ...previous, error, loading: false }))
      } finally {
        if (poll && !controller.signal.aborted) timeout = window.setTimeout(fetch, poll)
      }
    }
    fetch()
    return () => {
      controller.abort()
      window.clearTimeout(timeout)
    }
  }, [path, query, revision, poll])
  return { ...state, reload }
}
