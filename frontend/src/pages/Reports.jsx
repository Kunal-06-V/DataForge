import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Download, FileBarChart2, Plus } from 'lucide-react'
import { Button, Card, date, ErrorState, Field, LoadState, Modal, number, PageHeader, Pagination, Table } from '../components/UI'
import { useSession } from '../context/Session'
import { useAction } from '../hooks/useAction'
import { useData } from '../hooks/useData'
import { download, post } from '../services/api'

const names = { quality: 'Dataset quality report', performance: 'Pipeline performance report', errors: 'Error summary report' }

export function Reports() {
  const { path, can } = useSession()
  const [page, setPage] = useState(1)
  const [kind, setKind] = useState('quality')
  const [days, setDays] = useState(30)
  const [creating, setCreating] = useState(false)
  const [jobId, setJobId] = useState('')
  const action = useAction()
  const results = useData(path('/reports'), { page }, 3500)
  const preview = useData(path('/reports/preview'), { kind, days })
  return <>
    <PageHeader title="Reports center" description="Generate and download reports from your workspace data.">
      {can('Analyst') && <Button icon={Plus} variant="primary" onClick={() => setCreating(true)}>Generate report</Button>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    {jobId && <div className="notice">Report generation queued. <Link to={'/jobs?job=' + jobId}>Track this job</Link></div>}
    <Card title="Report preview" subtitle="Up to 15 recent records for the selected report."
      action={<div className="toolbar"><select aria-label="Report type" value={kind} onChange={event => setKind(event.target.value)}>
        {Object.entries(names).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select>
        <select aria-label="Report date range" value={days} onChange={event => setDays(Number(event.target.value))}>
          {[7, 30, 90, 365].map(value => <option key={value} value={value}>Last {value} days</option>)}</select></div>}>
      <LoadState request={preview}>{data => <Table columns={data.columns.map((label, key) => ({ key, label }))}
        rows={data.rows} emptyTitle="No data for this report range" />}</LoadState>
    </Card>
    <Card title="Report history"><LoadState request={results}>{data => <><Table rows={data.items} emptyTitle="No reports generated yet" columns={[
      { key: 'name', label: 'Report name', render: row => <span className="dataset-link"><span className="metric-icon tone-indigo"><FileBarChart2 size={16} /></span><strong>{row.name}</strong></span> },
      { key: 'kind', label: 'Type', render: row => names[row.kind] },
      { key: 'created_at', label: 'Generated at', render: row => date(row.created_at) },
      { key: 'row_count', label: 'Rows', render: row => number(row.row_count) },
      { key: 'format', label: 'Format', render: row => <span className="file-type">{row.format.toUpperCase()}</span> },
      { key: 'actions', label: '', render: row => <Button icon={Download} onClick={() =>
        action.run(() => download(path('/reports/' + row.id + '/download'), row.name + '.' + row.format))}>Download</Button> },
    ]} /><Pagination {...data} onChange={setPage} /></>}</LoadState></Card>
    {creating && <Generate kind={kind} days={days} onClose={() => setCreating(false)} onSuccess={id => {
      setJobId(id); setCreating(false); results.reload()
    }} />}
  </>
}

function Generate({ kind, days, onClose, onSuccess }) {
  const { path } = useSession()
  const [config, setConfig] = useState({ name: names[kind], kind, days, format: 'csv' })
  const action = useAction()
  const set = (key, value) => setConfig(previous => ({ ...previous, [key]: value }))
  return <Modal title="Generate report" onClose={onClose}>
    <form className="stack" onSubmit={async event => {
      event.preventDefault()
      const result = await action.run(() => post(path('/reports'), config), 'Report queued')
      if (result) onSuccess(result.id)
    }}>
      <Field label="Report type"><select value={config.kind} onChange={event => setConfig({
        ...config, kind: event.target.value, name: names[event.target.value],
      })}>{Object.entries(names).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></Field>
      <Field label="Report name"><input value={config.name} required maxLength={120} onChange={event => set('name', event.target.value)} /></Field>
      <div className="grid-two"><Field label="Export format"><select value={config.format} onChange={event => set('format', event.target.value)}>
        <option value="csv">CSV</option><option value="xlsx">Excel</option><option value="pdf">PDF</option>
      </select></Field><Field label="Reporting period (days)"><input type="number" min="1" max="365" required
        value={config.days} onChange={event => set('days', Number(event.target.value))} /></Field></div>
      <small className="muted">{config.format === 'pdf' ? 'PDF includes up to 200 recent records.' : 'CSV and Excel include up to 5,000 recent records.'}</small>
      {action.error && <ErrorState error={action.error} />}
      <div className="dialog-actions"><Button onClick={onClose}>Cancel</Button>
        <Button type="submit" variant="primary" busy={action.busy}>Generate report</Button></div>
    </form>
  </Modal>
}
