import axios from 'axios'

export const apiBase = import.meta.env.VITE_API_BASE || '/api/v1'
const options = { baseURL: apiBase, withCredentials: true, timeout: 30000, headers: { 'X-DataForge-Client': 'browser' } }
const authClient = axios.create(options)
export const api = axios.create(options)
let token = null
let inFlight = null
let generation = 0

export function setSession(session) {
  generation += 1
  token = session?.access_token ?? null
  window.dispatchEvent(new CustomEvent('dataforge:session', { detail: session?.user ?? null }))
}

export function refreshSession() {
  if (!inFlight) {
    const start = generation
    const refresh = () => authClient.post('/auth/refresh', undefined, { timeout: 90000 })
    const request = navigator.locks?.request ? navigator.locks.request('dataforge-session', refresh) : refresh()
    inFlight = request.then(({ data }) => {
      if (generation === start) setSession(data)
      return token
    }).catch(error => {
      if (generation === start && error.response?.status === 401) setSession(null)
      throw error
    }).finally(() => { inFlight = null })
  }
  return inFlight
}

api.interceptors.request.use(config => {
  if (token) config.headers.Authorization = 'Bearer ' + token
  return config
})

api.interceptors.response.use(response => response, async error => {
  const request = error.config
  if (error.response?.status !== 401 || !request || request._retried) {
    throw error
  }
  request._retried = true
  if (!token || request.headers.Authorization === 'Bearer ' + token) await refreshSession()
  return api(request)
})

export async function authenticate(path, values) {
  const { data } = await authClient.post('/auth/' + path, values, { timeout: 90000 })
  setSession(data)
}

export async function signOut() {
  await authClient.post('/auth/logout')
  setSession(null)
}

export function workspacePath(id, path = '') {
  return '/workspaces/' + id + path
}

export async function get(path, params, signal) {
  const { data } = await api.get(path, { params, signal })
  return data
}

export async function post(path, values, config) {
  return (await api.post(path, values, config)).data
}

export async function download(path, fallback) {
  const response = await api.get(path, { responseType: 'blob' })
  const disposition = response.headers['content-disposition'] || ''
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  const plain = disposition.match(/filename="([^"]+)"/i)?.[1]
  const filename = encoded ? decodeURIComponent(encoded) : plain || fallback
  const url = URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function errorMessage(error) {
  const detail = error.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map(item => item.loc.slice(1).join('.') + ' — ' + item.msg).join(' · ')
  return error.request && !error.response ? 'Could not reach the DataForge API.' : error.message || 'Something went wrong.'
}
