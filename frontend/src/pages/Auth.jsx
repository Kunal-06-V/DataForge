import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { ArrowRight, DatabaseZap, Eye, EyeOff, Layers3 } from 'lucide-react'
import { Button, ErrorState, Field } from '../components/UI'
import { useSession } from '../context/Session'
import { authenticate, post } from '../services/api'

const email = z.email('Enter a valid email address')
const password = z.string().min(12, 'Use at least 12 characters').max(256)
const schema = {
  login: z.object({ email, password: z.string().min(1, 'Enter your password').max(256) }),
  register: z.object({ name: z.string().trim().min(1, 'Enter your name').max(120), email, password }),
  'forgot-password': z.object({ email }),
  'reset-password': z.object({ password }),
}
const copy = {
  login: ['Sign in to DataForge', 'Access your workspace and keep your data moving.', 'Sign in to workspace'],
  register: ['Create your DataForge account', 'Start building reliable data workflows.', 'Create account'],
  'forgot-password': ['Reset your password', 'Enter the email address associated with your account.', 'Send reset link'],
  'reset-password': ['Choose a new password', 'Use a password with at least 12 characters.', 'Update password'],
}

export function Brand() {
  return <div className="brand"><span><DatabaseZap size={21} strokeWidth={2.2} /></span><strong>DataForge</strong></div>
}

function AuthFrame({ children }) {
  return <main className="auth-page"><div className="auth-content"><Brand />{children}
    <p className="auth-foot">Transform Raw Data Into Reliable Intelligence.</p>
  </div></main>
}

export function Auth({ mode }) {
  const { user } = useSession()
  const navigate = useNavigate()
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState('')
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm({
    resolver: zodResolver(schema[mode]), defaultValues: { name: '', email: '', password: '' },
  })
  const [title, description, action] = copy[mode]
  if (user && (mode === 'login' || mode === 'register')) return <Navigate to="/" replace />

  async function submit(values) {
    setError(null)
    setNotice('')
    try {
      if (mode === 'login' || mode === 'register') {
        await authenticate(mode, values)
        navigate('/')
      } else {
        const resetToken = new URLSearchParams(window.location.hash.slice(1)).get('token')
        if (mode === 'reset-password' && !resetToken) throw new Error('Open the reset link from your email.')
        const response = await post('/auth/' + mode, mode === 'reset-password' ? { ...values, token: resetToken } : values)
        setNotice(response.message)
      }
    } catch (failure) { setError(failure) }
  }

  return <AuthFrame><section className="auth-card"><h1>{title}</h1><p>{description}</p>
    <form onSubmit={handleSubmit(submit)} noValidate className="stack">
      {mode === 'register' && <Field label="Full name" error={errors.name?.message}><input autoComplete="name" placeholder="Alex Chen" {...register('name')} /></Field>}
      {mode !== 'reset-password' && <Field label="Email address" error={errors.email?.message}>
        <input type="email" autoComplete="email" placeholder="you@company.com" {...register('email')} />
      </Field>}
      {mode !== 'forgot-password' && <Field label="Password" error={errors.password?.message}>
        <div className="password"><input type={visible ? 'text' : 'password'} autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
          placeholder="Enter your password" {...register('password')} />
          <Button variant="ghost" icon={visible ? EyeOff : Eye} aria-label={visible ? 'Hide password' : 'Show password'} onClick={() => setVisible(!visible)} />
        </div></Field>}
      {mode === 'login' && <Link className="small-link" to="/forgot-password">Forgot password?</Link>}
      {error && <ErrorState error={error} />}{notice && <div className="notice" role="status">{notice}</div>}
      <Button type="submit" variant="primary" busy={isSubmitting} disabled={mode === 'reset-password' && Boolean(notice)}>{action}</Button>
    </form>
    <div className="auth-link">{mode === 'login' ? <>New to DataForge? <Link to="/register">Create an account</Link></> :
      mode === 'register' ? <>Already have an account? <Link to="/login">Sign in</Link></> : <Link to="/login">Back to sign in</Link>}</div>
  </section></AuthFrame>
}

export function WorkspaceForm({ onSuccess }) {
  const { createWorkspace } = useSession()
  const [error, setError] = useState(null)
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm({
    resolver: zodResolver(z.object({ name: z.string().trim().min(1, 'Enter a workspace name').max(120) })),
  })
  return <form className="stack" onSubmit={handleSubmit(async ({ name }) => {
    setError(null)
    try { await createWorkspace(name); onSuccess?.() } catch (failure) { setError(failure) }
  })}>
    <Field label="Workspace name" error={errors.name?.message}><input placeholder="Data Operations" {...register('name')} /></Field>
    {error && <ErrorState error={error} />}
    <Button busy={isSubmitting} type="submit" variant="primary" icon={ArrowRight}>Create workspace</Button>
  </form>
}

export function Onboarding() {
  return <AuthFrame><section className="auth-card"><div className="empty-icon"><Layers3 size={22} /></div>
    <h1>Create your workspace</h1><p>Give your team a shared home for datasets, pipelines, and reports.</p>
    <WorkspaceForm />
  </section></AuthFrame>
}
