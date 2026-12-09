import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Database, Download, FileCheck2, FileUp, FolderOpen, Plug, RotateCcw, Trash2, UploadCloud } from 'lucide-react'
import { Badge, Button, Card, Confirm, date, Empty, ErrorState, Field, LoadState, Modal, number, PageHeader,
  Pagination, percent, SearchBox, Table, Tabs } from '../components/UI'
import { useSession } from '../context/Session'
import { useAction } from '../hooks/useAction'
import { useData } from '../hooks/useData'
import { api, download, post } from '../services/api'

export function DataSelect({ value, onChange, label = 'Dataset', optional, items }) {
  return <Field label={label}><select value={value} onChange={event => onChange(event.target.value)} required={!optional}>
    <option value="">{optional ? 'All datasets' : 'Select a dataset'}</option>
    {(items || []).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
  </select></Field>
}

export function useReadyDatasets() {
  const { path } = useSession()
  return useData(path('/datasets'), { status: 'ready', limit: 100, sort: 'name' })
}

export function Datasets() {
  const { can, path } = useSession()
  const [query, setQuery] = useSearchParams()
  const [filters, setFilters] = useState({ format: '', sort: 'newest', page: 1 })
  const [selected, setSelected] = useState(null)
  const [showUpload, setShowUpload] = useState(false)
  const search = query.get('q') || ''
  const result = useData(path('/datasets'), { ...filters, search, format: filters.format || undefined }, 5000)
  const action = useAction()
  const navigate = useNavigate()
  const change = (key, value) => setFilters(previous => ({ ...previous, page: 1, [key]: value }))

  const columns = [
    { key: 'name', label: 'Dataset name', render: row => <Link className="dataset-link" to={'/datasets/' + row.id}>
      <span className="metric-icon tone-indigo"><Database size={16} /></span><span><strong>{row.name}</strong><small>{row.filename}</small></span></Link> },
    { key: 'format', label: 'Format', render: row => <span className="file-type">{row.format.toUpperCase()}</span> },
    { key: 'record_count', label: 'Records', render: row => number(row.record_count) },
    { key: 'column_count', label: 'Columns', render: row => number(row.column_count) },
    { key: 'completeness', label: 'Completeness', render: row => percent(row.profile.completeness) },
    { key: 'updated_at', label: 'Last updated', render: row => date(row.updated_at) },
    { key: 'status', label: 'Status', render: row => <Badge value={row.status} /> },
    { key: 'actions', label: '', render: row => <div className="toolbar">
      {row.status === 'ready' && <Button variant="ghost" icon={Download} aria-label={'Download ' + row.name} onClick={() =>
        action.run(() => download(path('/datasets/' + row.id + '/download'), row.filename))} />}
      {can('Data Engineer') && <Button variant="ghost" icon={Trash2} disabled={row.status === 'pending'} aria-label={'Delete ' + row.name} onClick={() => setSelected(row)} />}
    </div> },
  ]
  return <>
    <PageHeader title="Datasets" description="Browse, inspect, and manage your workspace datasets.">
      {can('Data Engineer') && <><Link className="btn btn-secondary" to="/sources"><Plug size={16} />Connect data source</Link>
        <Button icon={FileUp} variant="primary" onClick={() => setShowUpload(true)}>Upload dataset</Button></>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    <Card><div className="filterbar"><SearchBox value={search} onChange={value => { setQuery(value ? { q: value } : {}, { replace: true }); change('page', 1) }} placeholder="Search datasets…" />
      <select aria-label="File format" value={filters.format} onChange={event => change('format', event.target.value)}>
        <option value="">All formats</option>{['csv', 'xlsx', 'json'].map(format => <option key={format} value={format}>{format.toUpperCase()}</option>)}
      </select><select aria-label="Sort datasets" value={filters.sort} onChange={event => change('sort', event.target.value)}>
        <option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="name">Name</option><option value="records">Record count</option>
      </select></div>
      <LoadState request={result}>{data => <><Table columns={columns} rows={data.items} emptyTitle="No datasets found"
        emptyDescription={search ? 'Try another search.' : 'Upload a dataset or sync a connected source to get started.'} />
        <Pagination {...data} onChange={value => change('page', value)} /></>}</LoadState>
    </Card>
    {showUpload && <Upload onClose={() => setShowUpload(false)} onSuccess={id => navigate('/datasets/' + id)} />}
    {selected && <Confirm title={'Delete ' + selected.name + '?'} description="The dataset, its validation rules, and its quality reports will be deleted."
      onClose={() => setSelected(null)} onConfirm={async () => { await api.delete(path('/datasets/' + selected.id)); result.reload() }} />}
  </>
}

function Upload({ onClose, onSuccess }) {
  const { path } = useSession()
  const action = useAction()
  const [file, setFile] = useState(null)
  const [name, setName] = useState('')
  const [progress, setProgress] = useState(null)
  const valid = file && /\.(csv|xlsx|json)$/i.test(file.name)
  async function submit(event) {
    event.preventDefault()
    if (!valid) return
    const form = new FormData()
    form.append('file', file)
    if (name.trim()) form.append('name', name.trim())
    const data = await action.run(() => post(path('/datasets'), form, { timeout: 180000, onUploadProgress: progress =>
      setProgress(progress.total ? Math.round(progress.loaded / progress.total * 100) : null) }), 'Dataset uploaded. File inspection queued.')
    if (data) { onClose(); onSuccess(data.dataset.id) }
  }
  return <Modal title="Upload dataset" description="Choose a CSV, Excel, or JSON file." onClose={onClose}>
    <form className="stack" onSubmit={submit}>
      <label className="dropzone" onDragOver={event => event.preventDefault()} onDrop={event => { event.preventDefault(); setFile(event.dataTransfer.files[0]) }}>
        <UploadCloud size={28} /><strong>{file ? file.name : 'Drop a file here or browse'}</strong>
        <span>{file ? number(file.size) + ' bytes' : 'CSV, XLSX, or JSON'}</span>
        <input aria-label="Dataset file" type="file" accept=".csv,.xlsx,.json" onChange={event => setFile(event.target.files[0])} />
      </label>
      {file && !valid && <ErrorState error="Select a CSV, XLSX, or JSON file." />}
      <Field label="Dataset name (optional)"><input value={name} maxLength={160} onChange={event => setName(event.target.value)} placeholder="Defaults to the file name" /></Field>
      {action.error && <ErrorState error={action.error} />}
      {action.busy && progress != null && <progress value={progress} max="100" />}
      <div className="dialog-actions"><Button disabled={action.busy} onClick={onClose}>Cancel</Button>
        <Button type="submit" variant="primary" disabled={!valid} busy={action.busy}>Upload dataset</Button></div>
    </form>
  </Modal>
}

const tabs = [{ id: 'preview', label: 'Data preview' }, { id: 'schema', label: 'Schema' },
  { id: 'quality', label: 'Validation & quality' }, { id: 'history', label: 'Processing history' }]

export function DatasetDetail() {
  const { datasetId } = useParams()
  const { path, can } = useSession()
  const [tab, setTab] = useState('preview')
  const [page, setPage] = useState(1)
  const [restore, setRestore] = useState(null)
  const datasetPath = path('/datasets/' + datasetId)
  const result = useData(datasetPath, undefined, 4000)
  const action = useAction()
  const data = result.data
  const ready = data?.status === 'ready'
  const preview = useData(tab === 'preview' && ready ? datasetPath + '/preview' : null, { offset: (page - 1) * 25, limit: 25 })
  const history = useData(tab === 'history' && ready ? datasetPath + '/history' : null)
  const quality = useData(tab === 'quality' && ready ? path('/quality') : null, { dataset_id: datasetId })

  useEffect(() => { setPage(1); setTab('preview') }, [datasetId])
  return <LoadState request={result}>{item => <>
    <PageHeader title={item.name} description={item.filename + ' · ' + number(item.record_count) + ' records · ' + number(item.column_count) + ' columns'}>
      <Badge value={item.status} />
      {ready && <Button icon={Download} onClick={() => action.run(() => download(datasetPath + '/download', item.filename))}>Download</Button>}
      {ready && can('Analyst') && <Link className="btn btn-primary" to={'/validation?dataset=' + datasetId}><FileCheck2 size={16} />Validate</Link>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    {!ready ? <Card><Empty icon={FolderOpen} title={item.status === 'pending' ? 'File inspection is queued' : 'Dataset is unavailable'}
      description={item.error || 'You can track progress in Job monitor.'}><Link to="/jobs">Open Job monitor</Link></Empty></Card> : <>
      <Tabs items={tabs} value={tab} onChange={setTab} />
      <Card>
        {tab === 'preview' && <LoadState request={preview}>{value => <>
          <Table columns={value.columns.map(name => ({ key: name, label: name }))} rows={value.rows} emptyTitle="This dataset has no records" />
          <Pagination total={value.total} limit={25} page={page} onChange={setPage} />
        </>}</LoadState>}
        {tab === 'schema' && <Table columns={[
          { key: 'name', label: 'Column name' }, { key: 'data_type', label: 'Data type', className: 'mono' },
          { key: 'missing_count', label: 'Missing', render: row => number(row.missing_count) },
          { key: 'distinct_count', label: 'Distinct', render: row => number(row.distinct_count) },
        ]} rows={item.columns} />}
        {tab === 'quality' && <LoadState request={quality}>{value => <>
          <div className="inline-metrics">{['completeness', 'uniqueness', 'consistency'].map(label =>
            <div key={label}><span>{label}</span><b>{percent(item.profile[label])}</b></div>)}</div>
          <Table columns={[
            { key: 'score', label: 'Quality score', render: row => percent(row.score) },
            { key: 'created_at', label: 'Validated', render: row => date(row.created_at) },
            { key: 'invalid', label: 'Invalid records', render: row => number(row.metrics.invalid_records) },
            { key: 'details', label: '', render: row => <Link to={'/quality?report=' + row.id}>View report</Link> },
          ]} rows={value.items} emptyTitle="No validation reports yet" />
        </>}</LoadState>}
        {tab === 'history' && <LoadState request={history}>{items => <Table columns={[
          { key: 'name', label: 'Version', render: row => <Link to={'/datasets/' + row.id}>{row.name}</Link> },
          { key: 'operation', label: 'Operation', render: row => row.operation || 'Original' },
          { key: 'created_at', label: 'Created', render: row => date(row.created_at) },
          { key: 'actions', label: '', render: row => can('Analyst') && <Button icon={RotateCcw} onClick={() => setRestore(row)}>Restore version</Button> },
        ]} rows={items} />}</LoadState>}
      </Card>
    </>}
    {restore && <Confirm title="Restore this dataset version?" description="DataForge will create a new dataset version from the selected file."
      action="Restore version" onClose={() => setRestore(null)} onConfirm={async () => {
        await post(path('/datasets/' + restore.id + '/restore')); history.reload()
      }} />}
  </>}</LoadState>
}
