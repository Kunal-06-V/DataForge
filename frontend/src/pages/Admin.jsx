import { useState } from 'react'
import { Link } from 'react-router-dom'
import { BookOpen, Copy, KeyRound, Pencil, Plus, ShieldCheck, Trash2 } from 'lucide-react'
import { Badge, Button, Card, Confirm, date, Empty, ErrorState, Field, LoadState, Modal, PageHeader, Table, Tabs } from '../components/UI'
import { useSession } from '../context/Session'
import { useAction } from '../hooks/useAction'
import { useData } from '../hooks/useData'
import { api, apiBase, get, post } from '../services/api'

const roles = ['Viewer', 'Analyst', 'Data Engineer', 'Admin', 'Owner']

export function Keys() {
  const { path, can } = useSession()
  const result = useData(can('Admin') ? path('/keys') : null)
  const [creating, setCreating] = useState(false)
  const [secret, setSecret] = useState('')
  const [selected, setSelected] = useState(null)
  const action = useAction()
  return <>
    <PageHeader title="API keys" description="Manage scoped credentials for external integrations.">
      {can('Admin') && <Button icon={Plus} variant="primary" onClick={() => setCreating(true)}>Generate API key</Button>}
      <Link to="/documentation" className="btn btn-secondary"><BookOpen size={16} />API documentation</Link>
    </PageHeader>
    <Card>{can('Admin') ? <LoadState request={result}>{items => <Table rows={items} emptyTitle="No API keys yet" columns={[
      { key: 'name', label: 'Key name', render: row => <strong>{row.name}</strong> },
      { key: 'prefix', label: 'Key prefix', render: row => <code>{row.prefix}…</code> },
      { key: 'scopes', label: 'Permissions', render: row => row.scopes.join(', ') },
      { key: 'last_used_at', label: 'Last used', render: row => date(row.last_used_at) },
      { key: 'status', label: 'Status', render: row => <Badge value={row.revoked_at ? 'Revoked' : 'Active'} /> },
      { key: 'actions', label: '', render: row => !row.revoked_at && <Button onClick={() => setSelected(row)}>Revoke</Button> },
    ]} />}</LoadState> : <Empty title="API key management requires an Admin or Owner" icon={KeyRound} />}</Card>
    {creating && <KeyForm onClose={() => setCreating(false)} onSuccess={value => { setCreating(false); setSecret(value); result.reload() }} />}
    {secret && <Modal title="Copy your API key" description="Save this key now. Its full value is displayed only here." onClose={() => setSecret('')}>
      <div className="stack"><code className="code-box">{secret}</code>
        {action.error && <ErrorState error={action.error} />}
        <Button icon={Copy} onClick={() => action.run(() => navigator.clipboard.writeText(secret), 'API key copied')}>Copy key</Button>
      </div>
    </Modal>}
    {selected && <Confirm title={'Revoke ' + selected.name + '?'} action="Revoke key" description="Integrations using this key will lose access immediately."
      onClose={() => setSelected(null)} onConfirm={async () => { await api.delete(path('/keys/' + selected.id)); result.reload() }} />}
  </>
}

function KeyForm({ onClose, onSuccess }) {
  const { path } = useSession()
  const [name, setName] = useState('')
  const [scopes, setScopes] = useState(['read'])
  const action = useAction()
  return <Modal title="Generate API key" onClose={onClose}><form className="stack" onSubmit={async event => {
    event.preventDefault()
    const key = await action.run(() => post(path('/keys'), { name, scopes }))
    if (key) onSuccess(key.token)
  }}>
    <Field label="Key name"><input required value={name} maxLength={120} onChange={event => setName(event.target.value)} /></Field>
    <fieldset className="stack"><legend>Permissions</legend>
      {[['read', 'Read datasets, runs, reports, and analytics'], ['datasets:write', 'Upload and delete datasets'],
        ['jobs:write', 'Start, cancel, and retry processing jobs']].map(([scope, label]) => <label key={scope} className="check">
        <input type="checkbox" checked={scopes.includes(scope)} onChange={event =>
          setScopes(event.target.checked ? [...scopes, scope] : scopes.filter(item => item !== scope))} />{label}</label>)}
    </fieldset>
    {action.error && <ErrorState error={action.error} />}
    <div className="dialog-actions"><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary"
      busy={action.busy} disabled={!scopes.length}>Generate key</Button></div>
  </form></Modal>
}

export function Team() {
  const { path, can, workspace } = useSession()
  const result = useData(path('/members'))
  const [edit, setEdit] = useState(null)
  const [remove, setRemove] = useState(null)
  const writable = can('Admin')
  const available = roles.slice(0, roles.indexOf(workspace.role))
  return <>
    <PageHeader title="Team management" description="Manage workspace access and assign roles.">
      {writable && <Button variant="primary" icon={Plus} onClick={() => setEdit({})}>Add member</Button>}
    </PageHeader>
    <Card><LoadState request={result}>{items => <Table rows={items} columns={[
      { key: 'name', label: 'Name', render: row => <strong>{row.name}</strong> }, { key: 'email', label: 'Email' },
      { key: 'role', label: 'Role', render: row => <Badge value={row.role} /> },
      { key: 'actions', label: '', render: row => writable && available.includes(row.role) && <div className="toolbar">
        <Button icon={Pencil} onClick={() => setEdit(row)}>Edit role</Button>
        <Button icon={Trash2} variant="ghost" aria-label={'Remove ' + row.name} onClick={() => setRemove(row)} />
      </div> },
    ]} />}</LoadState></Card>
    {edit && <MemberForm member={edit} roles={available} onClose={() => setEdit(null)} onSaved={result.reload} />}
    {remove && <Confirm title={'Remove ' + remove.name + '?'} action="Remove member" description="This person will lose access to your workspace."
      onClose={() => setRemove(null)} onConfirm={async () => { await api.delete(path('/members/' + remove.id)); result.reload() }} />}
  </>
}

function MemberForm({ member, roles: choices, onClose, onSaved }) {
  const { path } = useSession()
  const [email, setEmail] = useState(member.email || '')
  const [role, setRole] = useState(member.role || 'Viewer')
  const action = useAction()
  return <Modal title={member.id ? 'Edit workspace role' : 'Add workspace member'}
    description={member.id ? member.email : 'Enter the email of a registered DataForge user.'} onClose={onClose}>
    <form className="stack" onSubmit={async event => {
      event.preventDefault()
      const result = await action.run(() => member.id ? api.patch(path('/members/' + member.id), { role }) :
        post(path('/members'), { email, role }), 'Workspace member saved')
      if (result) { onSaved(); onClose() }
    }}>
      {!member.id && <Field label="Email address"><input type="email" value={email} required onChange={event => setEmail(event.target.value)} /></Field>}
      <Field label="Role"><select value={role} onChange={event => setRole(event.target.value)}>
        {choices.map(item => <option key={item}>{item}</option>)}</select></Field>
      {action.error && <ErrorState error={action.error} />}
      <div className="dialog-actions"><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" busy={action.busy}>Save member</Button></div>
    </form>
  </Modal>
}

const sections = [{ id: 'general', label: 'General' }, { id: 'profile', label: 'Profile' }, { id: 'security', label: 'Security' }]

export function SettingsPage() {
  const { workspace, user, can, path, setUser, reload } = useSession()
  const [tab, setTab] = useState('general')
  const [workspaceName, setWorkspaceName] = useState(workspace.name)
  const [notifications, setNotifications] = useState(workspace.preferences.job_notifications !== false)
  const [name, setName] = useState(user.name)
  const [password, setPassword] = useState({ current_password: '', new_password: '' })
  const [selected, setSelected] = useState(null)
  const action = useAction()
  const sessions = useData(tab === 'security' ? '/auth/sessions' : null)
  const audit = useData(tab === 'security' && can('Admin') ? path('/audit') : null)
  return <>
    <PageHeader title="Settings" description="Configure workspace preferences, your account, and security." />
    <Tabs items={sections} value={tab} onChange={setTab} />
    {action.error && <ErrorState error={action.error} />}
    {tab === 'general' && <Card title="Workspace settings"><form className="padded stack form-narrow" onSubmit={async event => {
      event.preventDefault()
      if (await action.run(() => api.patch(path(''), { name: workspaceName, job_notifications: notifications }), 'Workspace settings saved')) await reload()
    }}>
      <Field label="Workspace name"><input required disabled={!can('Admin')} value={workspaceName} maxLength={120} onChange={event => setWorkspaceName(event.target.value)} /></Field>
      <label className="check"><input type="checkbox" checked={notifications} disabled={!can('Admin')}
        onChange={event => setNotifications(event.target.checked)} />Show job completion notifications</label>
      {can('Admin') && <Button variant="primary" type="submit" busy={action.busy}>Save changes</Button>}
    </form></Card>}
    {tab === 'profile' && <Card title="Account profile"><form className="padded stack form-narrow" onSubmit={async event => {
      event.preventDefault()
      const result = await action.run(() => api.patch('/auth/me', { name }), 'Profile updated')
      if (result) setUser(result.data)
    }}>
      <Field label="Name"><input required value={name} maxLength={120} onChange={event => setName(event.target.value)} /></Field>
      <Field label="Email"><input value={user.email} readOnly /></Field>
      <Button variant="primary" type="submit" busy={action.busy}>Save profile</Button>
    </form></Card>}
    {tab === 'security' && <>
      <Card title="Update password"><form className="padded stack form-narrow" onSubmit={async event => {
        event.preventDefault()
        const result = await action.run(() => post('/auth/password', password), 'Password updated')
        if (result) { setPassword({ current_password: '', new_password: '' }); sessions.reload() }
      }}>
        <Field label="Current password"><input value={password.current_password} type="password" autoComplete="current-password"
          required minLength={12} maxLength={256} onChange={event => setPassword({ ...password, current_password: event.target.value })} /></Field>
        <Field label="New password"><input value={password.new_password} type="password" autoComplete="new-password"
          required minLength={12} maxLength={256} onChange={event => setPassword({ ...password, new_password: event.target.value })} /></Field>
        <Button icon={ShieldCheck} variant="primary" type="submit" busy={action.busy}>Update password</Button>
      </form></Card>
      <Card title="Active sessions & API access" action={<Link to="/keys">Manage API keys</Link>}>
        <LoadState request={sessions}>{items => <Table rows={items} columns={[
          { key: 'label', label: 'Session', render: row => <span title={row.label}>{row.label.slice(0, 64)}</span> },
          { key: 'created_at', label: 'Created', render: row => date(row.created_at) },
          { key: 'expires_at', label: 'Expires', render: row => date(row.expires_at) },
          { key: 'actions', label: '', render: row => row.current ? <Badge value="Current session" /> : <Button onClick={() => setSelected(row)}>Revoke session</Button> },
        ]} />}</LoadState>
      </Card>
      {can('Admin') && <Card title="Recent audit logs"><LoadState request={audit}>{items => <Table rows={items} columns={[
        { key: 'action', label: 'Action' }, { key: 'resource', label: 'Resource', className: 'mono' },
        { key: 'created_at', label: 'Time', render: row => date(row.created_at) },
      ]} />}</LoadState></Card>}
    </>}
    {selected && <Confirm title="Revoke this session?" action="Revoke session" onClose={() => setSelected(null)} onConfirm={async () => {
      await api.delete('/auth/sessions/' + selected.id); sessions.reload()
    }} />}
  </>
}

export function Documentation() {
  const { workspace, path } = useSession()
  const [response, setResponse] = useState(null)
  const action = useAction()
  const docsRoot = apiBase.replace(/\/v1\/?$/, '')
  const endpoint = '/workspaces/' + workspace.id
  const curl = 'curl -H "X-API-Key: $DATAFORGE_API_KEY" ' + new URL(apiBase, window.location.origin).href + endpoint + '/datasets'

  return <>
    <PageHeader title="Documentation & API reference" description="Integrate DataForge with your applications and data workflows.">
      <a className="btn btn-primary" href={docsRoot + '/docs'} target="_blank" rel="noreferrer">Swagger UI</a>
      <a className="btn btn-secondary" href={docsRoot + '/redoc'} target="_blank" rel="noreferrer">ReDoc</a>
    </PageHeader>
    <Card title="Authentication" action={<Link to="/keys">Manage API keys</Link>}><div className="padded stack">
      <p>Send a bearer access token for a user session or an <code>X-API-Key</code> header for a scoped integration.</p>
      <code className="code-box">{curl}</code>
      <Button icon={Copy} onClick={() => action.run(() => navigator.clipboard.writeText(curl), 'Example copied')}>Copy cURL</Button>
    </div></Card>
    <Card title="Workspace endpoints"><Table rows={[
      { id: 'upload', method: 'POST', endpoint: endpoint + '/datasets', scope: 'datasets:write' },
      { id: 'datasets', method: 'GET', endpoint: endpoint + '/datasets', scope: 'read' },
      { id: 'validate', method: 'POST', endpoint: endpoint + '/datasets/{dataset_id}/validate', scope: 'jobs:write' },
      { id: 'run', method: 'POST', endpoint: endpoint + '/pipelines/{pipeline_id}/runs', scope: 'jobs:write' },
      { id: 'status', method: 'GET', endpoint: endpoint + '/runs/{run_id}', scope: 'read' },
      { id: 'analytics', method: 'GET', endpoint: endpoint + '/analytics', scope: 'read' },
    ]} columns={[{ key: 'method', label: 'Method', render: row => <Badge value={row.method} /> },
      { key: 'endpoint', label: 'Path', className: 'mono' }, { key: 'scope', label: 'API key scope', className: 'mono' }]} /></Card>
    <Card title="Test dataset retrieval"><div className="padded stack">
      <p>Use your active session to request a sample of your workspace dataset metadata.</p>
      {action.error && <ErrorState error={action.error} />}
      <Button busy={action.busy} onClick={async () => {
        const data = await action.run(() => get(path('/datasets'), { limit: 2 }))
        if (data) setResponse(data)
      }}>Send test request</Button>
      {response && <pre className="code-box">{JSON.stringify(response, null, 2)}</pre>}
    </div></Card>
  </>
}
