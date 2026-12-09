import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Activity, Ban, Download, RefreshCw, RotateCcw } from 'lucide-react'
import { Badge, Button, Card, Confirm, date, duration, Empty, ErrorState, LoadState, Modal, number,
  PageHeader, Pagination, SearchBox, Table } from '../components/UI'
import { useSession } from '../context/Session'
import { useAction } from '../hooks/useAction'
import { useData } from '../hooks/useData'
import { post } from '../services/api'
import { runColumns } from './Dashboard'

const statuses = [['', 'All statuses'], ['pending', 'Queued'], ['running', 'Running'], ['success', 'Success'], ['failed', 'Failed'], ['cancelled', 'Cancelled']]

export function Monitoring({ mode }) {
  const { path, can } = useSession()
  const [params, setParams] = useSearchParams()
  const [filters, setFilters] = useState({ search: '', status: '', page: 1 })
  const [confirmation, setConfirmation] = useState(null)
  const action = useAction()
  const isJobs = mode === 'jobs'
  const base = path(isJobs ? '/jobs' : '/runs')
  const selected = params.get(isJobs ? 'job' : 'run')
  const result = useData(base, { ...filters, status: filters.status || undefined }, 5000)
  const detail = useData(selected ? base + '/' + selected : null, undefined, 3000)
  const change = (key, value) => setFilters(previous => ({ ...previous, page: 1, [key]: value }))
  const select = id => setParams(id ? { [isJobs ? 'job' : 'run']: id } : {})

  const jobColumns = [
    { key: 'label', label: 'Job', render: row => <strong>{row.label}</strong> },
    { key: 'kind', label: 'Job type' },
    { key: 'progress', label: 'Progress', render: row => <div className="progress-cell">
      <progress value={row.progress} max="100" /><small>{number(row.progress)}%</small></div> },
    { key: 'records', label: 'Records', render: row => number(row.records) },
    { key: 'duration', label: 'Duration', render: row => duration(row.started_at, row.completed_at) },
    { key: 'status', label: 'Status', render: row => <Badge value={row.cancel_requested && row.status === 'running' ? 'Cancelling' : row.status} /> },
    { key: 'created_at', label: 'Queued at', render: row => date(row.created_at) },
  ]
  const columns = [
    ...(isJobs ? jobColumns : [{ key: 'id', label: 'Run ID', className: 'mono', render: row => row.id.slice(0, 8) }, ...runColumns,
      { key: 'trigger', label: 'Trigger' }, ...(mode === 'history' ? [{ key: 'completed_at', label: 'Completed at', render: row => date(row.completed_at) }] : [])]),
    { key: 'actions', label: '', render: row => <Button onClick={() => select(row.id)}>{isJobs ? 'Details' : 'View logs'}</Button> },
  ]
  function allowed(row) { return can('Data Engineer') || (can('Analyst') && !['pipeline', 'source', 'ingest'].includes(row.kind)) }
  async function changeJob({ row, operation }) {
    const id = isJobs ? row.id : row.job_id
    const changed = await post(path('/jobs/' + id + '/' + operation))
    if (operation === 'retry' && isJobs) select(changed.id)
    if (operation === 'retry' && !isJobs) select(null)
    result.reload()
    detail.reload()
  }

  return <>
    <PageHeader title={{ jobs: 'Job monitor', runs: 'Pipeline runs', history: 'Execution history' }[mode]}
      description={isJobs ? 'Track queued, active, and completed background processing.' : 'Inspect pipeline execution, performance, and stage logs.'}>
      <Button icon={RefreshCw} onClick={result.reload}>Refresh</Button>
      {!isJobs && can('Analyst') && <Button icon={Download} busy={action.busy} onClick={() => action.run(() =>
        post(path('/reports'), { name: 'Pipeline execution history', kind: 'performance', format: 'csv', days: 90 }), 'CSV export queued in Reports')}>Export CSV</Button>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    <Card>
      <div className="filterbar"><SearchBox value={filters.search} placeholder={isJobs ? 'Search jobs…' : 'Search pipeline runs…'} onChange={value => change('search', value)} />
        <select aria-label="Filter by status" value={filters.status} onChange={event => change('status', event.target.value)}>
          {statuses.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></div>
      <LoadState request={result}>{data => <><Table rows={data.items} columns={columns} emptyTitle={isJobs ? 'No jobs found' : 'No runs found'} />
        <Pagination {...data} onChange={value => change('page', value)} /></>}</LoadState>
    </Card>
    {selected && <Modal title={isJobs ? 'Job details' : 'Execution details'} onClose={() => select(null)} wide>
      <LoadState request={detail}>{row => <div className="stack">
        <div className="toolbar"><strong>{row.label}</strong><Badge value={row.status} /><span className="mono muted">{row.id}</span></div>
        {row.error && <ErrorState error={row.error} />}
        <div className="inline-metrics"><div><span>Started</span><b>{date(row.started_at)}</b></div>
          <div><span>Duration</span><b>{duration(row.started_at, row.completed_at)}</b></div>
          <div><span>Records processed</span><b>{number(row.records)}</b></div></div>
        {row.steps && <Table rows={row.steps} rowKey="node_id" columns={[
          { key: 'kind', label: 'Stage' }, { key: 'status', label: 'Status', render: step => <Badge value={step.status} /> },
          { key: 'duration', label: 'Duration', render: step => duration(step.started_at, step.completed_at) },
          { key: 'records', label: 'Records', render: step => number(step.records) },
          { key: 'message', label: 'Log' },
        ]} />}
        {row.result?.run_id && isJobs && <Link to={'/runs?run=' + row.result.run_id}>View pipeline run</Link>}
        {row.result?.dataset_id && <Link to={'/datasets/' + row.result.dataset_id}>Open output dataset</Link>}
        {row.result?.dataset_ids?.map((id, index) => <Link key={id} to={'/datasets/' + id}>Open output dataset {index + 1}</Link>)}
        {row.result?.report_id && row.kind === 'report' && <Link to="/reports">Open reports</Link>}
        {row.result?.report_id && row.kind === 'validate' && <Link to={'/quality?report=' + row.result.report_id}>Open quality report</Link>}
        {row.status === 'pending' && <Empty icon={Activity} title="Waiting for a worker" />}
        {allowed(row) && <div className="dialog-actions">
          {['pending', 'running'].includes(row.status) && <Button icon={Ban} disabled={row.cancel_requested} onClick={() =>
            setConfirmation({ row, operation: 'cancel' })}>Cancel {isJobs ? 'job' : 'run'}</Button>}
          {['failed', 'cancelled'].includes(row.status) && <Button icon={RotateCcw} onClick={() =>
            setConfirmation({ row, operation: 'retry' })}>Retry {isJobs ? 'job' : 'run'}</Button>}
        </div>}
      </div>}</LoadState>
    </Modal>}
    {confirmation && <Confirm title={confirmation.operation === 'cancel' ? 'Cancel this job?' : 'Retry this job?'}
      action={confirmation.operation === 'cancel' ? 'Cancel job' : 'Retry job'} onClose={() => setConfirmation(null)}
      onConfirm={() => changeJob(confirmation)} />}
  </>
}
