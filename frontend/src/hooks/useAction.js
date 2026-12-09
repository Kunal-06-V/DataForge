import { useState } from 'react'
import { useSession } from '../context/Session'

export function useAction() {
  const { notify } = useSession()
  const [state, setState] = useState({ busy: false, error: null })
  async function run(action, message) {
    setState({ busy: true, error: null })
    try {
      const data = await action()
      if (message) notify(typeof message === 'function' ? message(data) : message)
      setState({ busy: false, error: null })
      return data
    } catch (error) {
      setState({ busy: false, error })
      return null
    }
  }
  return { ...state, run }
}
