import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Braces, Database, FileSpreadsheet, FileText, Plug, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { Badge, Button, Card, Confirm, date, ErrorState, Field, LoadState, Modal, PageHeader, Table } from '../components/UI'
import { useSession } from '../context/Session'
import { useData } from '../hooks/useData'
import { useAction } from '../hooks/useAction'
import { api, post } from '../services/api'

export function Sources() {
  const { path, can } = useSession()
  const [creating, setCreating] = useState('')
  const [selected, setSelected] = useState(null)
  const result = useData(path('/sources'), undefined, 6000)
  const action = useAction()
  const writable = can('Data Engineer')
  const cards = [
    ['CSV upload', FileText, 'Delimiters and header-based schema detection.', 'csv'],
    ['Excel upload', FileSpreadsheet, 'Import the first sheet of an XLSX workbook.', 'xlsx'],
    ['JSON upload', Braces, 'Import an array of record objects.', 'json'],
    ['PostgreSQL', Database, 'Read a table through a PostgreSQL connection.', 'postgres'],
    ['REST API', Plug, 'Ingest JSON over HTTPS with headers and pagination.', 'rest'],
  ]
  return <>
    <PageHeader title="Data sources" description="Connect files, databases, and API endpoints to your workspace.">
      {writable && <Button variant="primary" icon={Plus} onClick={() => setCreating('postgres')}>Connect data source</Button>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    <div className="source-grid">{cards.map(([title, Icon, description, kind]) => <Card key={kind} className="source-card">
      <span className="metric-icon tone-indigo"><Icon size={19} /></span><h2>{title}</h2><p>{description}</p>
      {writable && (['postgres', 'rest'].includes(kind) ? <Button onClick={() => setCreating(kind)}>Connect</Button> :
        <Link className="btn btn-secondary" to="/datasets">Open datasets</Link>)}
    </Card>)}</div>
    <Card title="Connected sources"><LoadState request={result}>{items => <Table rows={items} emptyTitle="No connected sources yet" columns={[
      { key: 'name', label: 'Source name', render: row => <strong>{row.name}</strong> },
      { key: 'kind', label: 'Type', render: row => <Badge value={row.kind === 'postgres' ? 'PostgreSQL' : 'REST API'} /> },
      { key: 'endpoint', label: 'Endpoint', render: row => row.public_config.host || row.public_config.endpoint },
      { key: 'last_sync_at', label: 'Last sync', render: row => date(row.last_sync_at) },
      { key: 'created_at', label: 'Created at', render: row => date(row.created_at) },
      { key: 'actions', label: '', render: row => writable && <div className="toolbar">
        <Button disabled={action.busy} onClick={() => action.run(() => post(path('/sources/' + row.id + '/test')), 'Connection verified')}>Test</Button>
        <Button icon={RefreshCw} disabled={action.busy} onClick={() => action.run(() => post(path('/sources/' + row.id + '/sync')), 'Source sync queued in Job monitor')}>Sync now</Button>
        <Button icon={Trash2} variant="ghost" aria-label={'Remove ' + row.name} onClick={() => setSelected(row)} />
      </div> },
    ]} />}</LoadState></Card>
    {creating && <SourceForm initial={creating} onClose={() => setCreating('')} onSaved={result.reload} />}
    {selected && <Confirm title={'Remove ' + selected.name + '?'} description="Existing imported datasets remain available."
      onClose={() => setSelected(null)} onConfirm={async () => { await api.delete(path('/sources/' + selected.id)); result.reload() }} />}
  </>
}

const fields = {
  postgres: [
    ['host', 'Host', 'text', true], ['port', 'Port', 'number', true], ['database', 'Database', 'text', true],
    ['username', 'Username', 'text', true], ['password', 'Password', 'password', true],
    ['schema_name', 'Schema', 'text', true], ['table', 'Table', 'text', true],
  ],
  rest: [
    ['url', 'HTTPS URL', 'url', true], ['bearer_token', 'Bearer token (optional)', 'password'],
    ['records_key', 'Record array path (optional)', 'text'], ['page_param', 'Page query parameter (optional)', 'text'],
    ['max_pages', 'Maximum pages', 'number', true], ['timeout', 'Timeout in seconds', 'number', true],
  ],
}
const initialConfig = { postgres: { port: 5432, schema_name: 'public', sslmode: 'verify-full' },
  rest: { method: 'GET', max_pages: 1, timeout: 10 } }

function SourceForm({ initial, onClose, onSaved }) {
  const { path } = useSession()
  const [kind, setKind] = useState(initial)
  const [name, setName] = useState('')
  const [config, setConfig] = useState(initialConfig[initial])
  const [headers, setHeaders] = useState('')
  const [body, setBody] = useState('')
  const action = useAction()
  async function submit(event) {
    event.preventDefault()
    const test = event.nativeEvent.submitter?.value === 'test'
    const payload = { name, kind, config: { ...config } }
    const result = await action.run(() => {
      if (kind === 'rest') {
        payload.config.headers = headers.trim() ? JSON.parse(headers) : {}
        if (config.method === 'POST') payload.config.body = body.trim() ? JSON.parse(body) : {}
      }
      return post(path('/sources' + (test ? '/test' : '')), payload, { timeout: 40000 })
    }, test ? 'Connection verified' : 'Source connected')
    if (result && !test) { onSaved(); onClose() }
  }
  function change(key, value) { setConfig(previous => ({ ...previous, [key]: value })) }
  return <Modal title="Connect data source" onClose={onClose} wide>
    <form className="stack" onSubmit={submit}>
      <div className="grid-two">
        <Field label="Source type"><select value={kind} onChange={event => {
          setKind(event.target.value); setConfig(initialConfig[event.target.value])
        }}><option value="postgres">PostgreSQL</option><option value="rest">REST API</option></select></Field>
        <Field label="Source name"><input value={name} required maxLength={120} onChange={event => setName(event.target.value)} /></Field>
      </div>
      <div className="grid-two">
        {fields[kind].map(([key, label, type, required]) => <Field key={key} label={label}>
          <input type={type} value={config[key] ?? ''} required={required} min={type === 'number' ? 1 : undefined}
            autoComplete={type === 'password' ? 'new-password' : undefined} onChange={event =>
              change(key, type === 'number' ? Number(event.target.value) : event.target.value)} />
        </Field>)}
        {kind === 'postgres' ? <Field label="TLS mode"><select value={config.sslmode} onChange={event => change('sslmode', event.target.value)}>
          <option value="verify-full">Verify server and hostname</option><option value="require">Require encryption</option><option value="disable">Disable for allowlisted hosts</option>
        </select></Field> : <Field label="HTTP method"><select value={config.method} onChange={event => change('method', event.target.value)}><option>GET</option><option>POST</option></select></Field>}
      </div>
      {kind === 'rest' && <><Field label="Headers (JSON object, optional)"><textarea className="mono" value={headers} onChange={event => setHeaders(event.target.value)} rows={3} /></Field>
        {config.method === 'POST' && <Field label="Request body (JSON object)"><textarea className="mono" value={body} onChange={event => setBody(event.target.value)} rows={3} /></Field>}</>}
      {action.error && <ErrorState error={action.error} />}
      <div className="dialog-actions"><Button onClick={onClose}>Cancel</Button><Button busy={action.busy} type="submit" value="test">Test connection</Button>
        <Button busy={action.busy} variant="primary" type="submit" value="save">Save connection</Button></div>
    </form>
  </Modal>
}
