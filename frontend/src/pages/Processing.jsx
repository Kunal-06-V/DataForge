import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowDown, ArrowUp, Download, FlaskConical, Pencil, Play, Plus, Trash2 } from 'lucide-react'
import { Badge, Button, Card, Confirm, date, Empty, ErrorState, Field, LoadState, Modal, number, PageHeader, Pagination, percent, Table } from '../components/UI'
import { useSession } from '../context/Session'
import { useAction } from '../hooks/useAction'
import { useData } from '../hooks/useData'
import { api, download, post } from '../services/api'
import { DataSelect, useReadyDatasets } from './Datasets'
import { Trend } from './Dashboard'

const types = ['integer', 'number', 'string', 'boolean', 'date', 'datetime']
const rules = {
  required: 'Required field', email: 'Email format', numeric: 'Numeric validation', date: 'Date format',
  unique: 'Unique values', min: 'Minimum value', max: 'Maximum value', length: 'String length',
  regex: 'Regular expression', allowed: 'Allowed values', type: 'Data type',
}
const clean = {
  deduplicate: 'Remove duplicates', missing: 'Handle missing values', trim: 'Trim whitespace',
  standardize: 'Standardize text', convert: 'Convert data type', normalize_date: 'Normalize dates',
  remove_special: 'Remove special characters', replace: 'Replace values', filter: 'Filter rows', drop: 'Remove columns',
}
const transform = {
  calculate: 'Create calculated column', rename: 'Rename column', filter: 'Filter rows', sort: 'Sort data',
  group: 'Group and aggregate', join: 'Join datasets', merge: 'Merge columns', split: 'Split columns', convert: 'Convert data type',
}
const labels = { ...clean, ...transform }
const modes = { cleaning: clean, transformation: transform }

function useDatasetSelection() {
  const { path } = useSession()
  const [params, setParams] = useSearchParams()
  const id = params.get('dataset') || ''
  const datasets = useReadyDatasets()
  const selected = useData(id ? path('/datasets/' + id) : null)
  return { id, setId: value => setParams(value ? { dataset: value } : {}), datasets, selected,
    base: id ? path('/datasets/' + id) : null }
}

function DatasetPicker({ selection }) {
  return <Card className="padded"><LoadState request={selection.datasets}>{data =>
    <DataSelect value={selection.id} onChange={selection.setId} items={data.items} />}</LoadState></Card>
}

function SelectInput({ label, value, onChange, items, placeholder, required = true }) {
  return <Field label={label}><select value={value || ''} onChange={event => onChange(event.target.value)} required={required}>
    {placeholder && <option value="">{placeholder}</option>}
    {items.map(item => typeof item === 'string' ? <option key={item} value={item}>{item}</option> :
      <option key={item[0]} value={item[0]}>{item[1]}</option>)}
  </select></Field>
}

function TextInput({ label, value, onChange, ...props }) {
  return <Field label={label}><input {...props} value={value ?? ''} onChange={event => onChange(event.target.value)} /></Field>
}

export function Validation() {
  const { path, can } = useSession()
  const selection = useDatasetSelection()
  const [edit, setEdit] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const [jobId, setJobId] = useState('')
  const action = useAction()
  const rulesResult = useData(selection.base && selection.base + '/rules')
  const reports = useData(selection.id && path('/quality'), { dataset_id: selection.id, limit: 1 }, 3500)
  const job = useData(jobId && path('/jobs/' + jobId), undefined, 1800)
  const report = reports.data?.items[0]
  const columns = selection.selected.data?.columns.map(column => column.name) ?? []

  return <>
    <PageHeader title="Data validation" description="Define column rules and inspect failures against your datasets.">
      {can('Analyst') && selection.id && <Button icon={Play} variant="primary" busy={action.busy}
        onClick={async () => { const data = await action.run(() => post(selection.base + '/validate'), 'Validation queued'); if (data) setJobId(data.id) }}>Run validation</Button>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    <DatasetPicker selection={selection} />
    {job.data && <div className="notice"><Badge value={job.data.status} />{job.data.error || job.data.label}<Link to={'/jobs?job=' + jobId}>View job</Link></div>}
    {selection.id ? <>
      <Card title="Validation rule builder" action={can('Analyst') && <Button icon={Plus} onClick={() => setEdit({})} disabled={!columns.length}>Add rule</Button>}>
        <LoadState request={rulesResult}>{items => <Table rows={items} emptyTitle="No rules configured" columns={[
          { key: 'column', label: 'Column' }, { key: 'kind', label: 'Rule', render: row => rules[row.kind] },
          { key: 'severity', label: 'Severity', render: row => <Badge value={row.severity} /> },
          { key: 'config', label: 'Configuration', render: row => Object.keys(row.config).length ? <code>{JSON.stringify(row.config)}</code> : '—' },
          { key: 'actions', label: '', render: row => can('Analyst') && <div className="toolbar">
            <Button icon={Pencil} variant="ghost" aria-label="Edit rule" onClick={() => setEdit(row)} />
            <Button icon={Trash2} variant="ghost" aria-label="Delete rule" onClick={() => setDeleting(row)} />
          </div> },
        ]} />}</LoadState>
      </Card>
      {report ? <QualityDetails id={report.id} /> : <Card title="Validation results"><Empty title="No validation results yet"
        description="Run validation to calculate quality metrics and locate invalid records." icon={FlaskConical} /></Card>}
    </> : <Card><Empty title="Select a dataset to define rules" /></Card>}
    {edit && <RuleForm key={edit.id || 'new'} columns={columns} rule={edit} url={selection.base + '/rules'} onClose={() => setEdit(null)} refresh={rulesResult.reload} />}
    {deleting && <Confirm title="Delete this validation rule?" onClose={() => setDeleting(null)} onConfirm={async () => {
      await api.delete(selection.base + '/rules/' + deleting.id); rulesResult.reload()
    }} />}
  </>
}

function RuleForm({ columns, rule, url, onClose, refresh }) {
  const [data, setData] = useState({ column: rule.column || columns[0], kind: rule.kind || 'required', severity: rule.severity || 'error' })
  const [config, setConfig] = useState({
    ...rule.config, values: rule.config?.values?.join(', ') || '',
  })
  const action = useAction()
  const field = name => ({ value: config[name], onChange: value => setConfig(previous => ({ ...previous, [name]: value })) })
  const set = (name, value) => setData(previous => ({ ...previous, [name]: value }))
  async function submit(event) {
    event.preventDefault()
    const options = {
      min: { value: Number(config.value) }, max: { value: Number(config.value) },
      length: { min: Number(config.min || 0), max: Number(config.max || 262144) },
      regex: { pattern: config.pattern }, allowed: { values: config.values.split(',').map(item => item.trim()).filter(Boolean) },
      type: { type: config.type }, date: config.format ? { format: config.format } : {},
    }
    const value = { ...data, config: options[data.kind] || {} }
    const result = await action.run(() => rule.id ? api.put(url + '/' + rule.id, value) : post(url, value), 'Validation rule saved')
    if (result) { refresh(); onClose() }
  }
  return <Modal title={rule.id ? 'Edit validation rule' : 'Add validation rule'} onClose={onClose}>
    <form className="stack" onSubmit={submit}>
      <SelectInput label="Column" items={columns} value={data.column} onChange={value => set('column', value)} />
      <SelectInput label="Rule type" items={Object.entries(rules)} value={data.kind} onChange={value => set('kind', value)} />
      <SelectInput label="Severity" items={['error', 'warning', 'info']} value={data.severity} onChange={value => set('severity', value)} />
      {['min', 'max'].includes(data.kind) && <TextInput label="Value" type="number" step="any" required {...field('value')} />}
      {data.kind === 'length' && <div className="grid-two"><TextInput label="Minimum length" type="number" min="0" {...field('min')} />
        <TextInput label="Maximum length" type="number" min="0" {...field('max')} /></div>}
      {data.kind === 'regex' && <TextInput label="Pattern" required {...field('pattern')} />}
      {data.kind === 'date' && <TextInput label="Date format (optional)" placeholder="%Y-%m-%d" {...field('format')} />}
      {data.kind === 'allowed' && <TextInput label="Allowed values (comma-separated)" required {...field('values')} />}
      {data.kind === 'type' && <SelectInput label="Expected type" items={types} placeholder="Select a type" {...field('type')} />}
      {action.error && <ErrorState error={action.error} />}
      <div className="dialog-actions"><Button onClick={onClose}>Cancel</Button>
        <Button busy={action.busy} variant="primary" type="submit">Save rule</Button></div>
    </form>
  </Modal>
}

function setupOperation(operation) {
  return Object.fromEntries(Object.entries(operation?.config || {}).map(([key, value]) => [
    key, key === 'columns' || key === 'targets' ? value.join(', ') : value,
  ]))
}

export function OperationForm({ mode, operation, datasets, columns, onSave, onClose }) {
  const [kind, setKind] = useState(operation?.type || Object.keys(modes[mode])[0])
  const [config, setConfig] = useState(setupOperation(operation))
  const needsColumn = ['rename', 'convert', 'normalize_date', 'replace', 'split'].includes(kind)
  const needsColumns = ['drop', 'sort', 'merge', 'group'].includes(kind)
  const optionalColumns = ['deduplicate', 'missing', 'trim', 'standardize', 'remove_special'].includes(kind)
  const field = name => ({ value: config[name], onChange: value => setConfig(previous => ({ ...previous, [name]: value })) })
  const specs = config.aggregations?.[0] || {}
  const spec = (name, fallback = '') => ({ value: specs[name] || fallback,
    onChange: value => setConfig(previous => ({ ...previous, aggregations: [{ ...specs, [name]: value }] })) })
  function submit(event) {
    event.preventDefault()
    const values = { ...config }
    for (const key of ['columns', 'targets']) {
      if (values[key]?.trim()) values[key] = values[key].split(',').map(value => value.trim()).filter(Boolean)
      else delete values[key]
    }
    if (kind === 'group') values.aggregations = [{ function: 'count', ...specs }, ...(config.aggregations || []).slice(1)]
    if (kind === 'missing') values.strategy ||= 'fill'
    if (kind === 'standardize') values.case ||= 'lower'
    if (kind === 'join') values.how ||= 'inner'
    onSave({ type: kind, config: values })
  }
  return <Modal title={operation ? 'Edit operation' : 'Configure operation'} onClose={onClose}>
    <form className="stack" onSubmit={submit}>
      <SelectInput label="Operation" value={kind} items={Object.entries(modes[mode])} onChange={value => { setKind(value); setConfig({}) }} />
      {!!columns.length && <small className="muted">Input columns: {columns.join(', ')}</small>}
      {needsColumn && <TextInput label="Column" required {...field('column')} />}
      {(needsColumns || optionalColumns) && <TextInput label={'Columns, comma-separated' + (optionalColumns ? ' (optional)' : '')} required={needsColumns} {...field('columns')} />}
      {['rename', 'calculate', 'merge'].includes(kind) && <TextInput label="Output column name" required {...field('target')} />}
      {['filter', 'calculate'].includes(kind) && <TextInput label="Expression" className="mono" required placeholder={kind === 'filter' ? 'quantity > 0' : 'quantity * price'} {...field('expression')} />}
      {kind === 'convert' && <SelectInput label="Output type" items={types} placeholder="Select a type" {...field('type')} />}
      {kind === 'normalize_date' && <TextInput label="Input date format (optional)" placeholder="%m/%d/%Y" {...field('format')} />}
      {kind === 'missing' && <><SelectInput label="Strategy" items={[['fill', 'Fill missing cells'], ['drop', 'Drop rows with missing cells']]} {...field('strategy')} value={config.strategy || 'fill'} />
        {(config.strategy || 'fill') === 'fill' && <TextInput label="Fill value" {...field('value')} />}</>}
      {kind === 'standardize' && <SelectInput label="Text case" items={['lower', 'upper', 'title']} {...field('case')} value={config.case || 'lower'} />}
      {kind === 'replace' && <div className="grid-two"><TextInput label="Find value" required {...field('from')} /><TextInput label="Replace with" {...field('to')} /></div>}
      {kind === 'sort' && <label className="check"><input type="checkbox" checked={!!config.descending} onChange={event => field('descending').onChange(event.target.checked)} />Descending</label>}
      {['merge', 'split'].includes(kind) && <TextInput label="Separator" value={config.separator ?? ' '} onChange={field('separator').onChange} required />}
      {kind === 'split' && <TextInput label="Output columns, comma-separated" required {...field('targets')} />}
      {kind === 'join' && <>
        <DataSelect label="Join dataset" items={datasets} value={config.dataset_id || ''} onChange={field('dataset_id').onChange} />
        <div className="grid-two"><TextInput label="Left key" required {...field('left_on')} /><TextInput label="Right key" required {...field('right_on')} /></div>
        <SelectInput label="Join type" items={['inner', 'left']} {...field('how')} value={config.how || 'inner'} />
      </>}
      {kind === 'group' && <>
        <SelectInput label="Aggregation" items={['count', 'sum', 'avg', 'min', 'max']} {...spec('function', 'count')} />
        <TextInput label="Aggregate column" required={!!specs.function && specs.function !== 'count'} {...spec('column')} />
        <TextInput label="Aggregate output name" required {...spec('target')} />
      </>}
      <div className="dialog-actions"><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit">Save operation</Button></div>
    </form>
  </Modal>
}

function Records({ rows, emptyTitle }) {
  const columns = [...new Set(rows.flatMap(row => Object.keys(row)))].map(key => ({ key, label: key }))
  return <Table rows={rows} emptyTitle={emptyTitle} columns={columns} />
}

export function Studio({ mode }) {
  const selection = useDatasetSelection()
  const { path, can } = useSession()
  const [operations, setOperations] = useState([])
  const [name, setName] = useState('')
  const [edit, setEdit] = useState(null)
  const [preview, setPreview] = useState(null)
  const [jobId, setJobId] = useState('')
  const action = useAction()
  const job = useData(jobId && path('/jobs/' + jobId), undefined, 2200)
  const payload = { name: name.trim() || (selection.selected.data?.name.slice(0, 100) + ' · ' + mode), mode, operations }
  function change(steps) { setOperations(steps); setPreview(null) }
  function move(index, offset) {
    const steps = [...operations]
    ;[steps[index], steps[index + offset]] = [steps[index + offset], steps[index]]
    change(steps)
  }
  async function process(isPreview) {
    const data = await action.run(() => post(selection.base + '/process' + (isPreview ? '/preview' : ''), payload),
      isPreview ? null : 'Processing queued')
    if (data && isPreview) setPreview(data)
    else if (data) setJobId(data.id)
  }

  return <>
    <PageHeader title={mode === 'cleaning' ? 'Data cleaning studio' : 'Transformation builder'}
      description="Configure processing steps and create a new version of your dataset.">
      {can('Analyst') && <>
        <Button disabled={!operations.length || !selection.id || operations.some(item => item.type === 'join')} onClick={() => process(true)}>Preview changes</Button>
        <Button icon={Play} variant="primary" disabled={!operations.length || !selection.id} busy={action.busy} onClick={() => process(false)}>
          {mode === 'cleaning' ? 'Apply changes' : 'Execute transformation'}</Button>
      </>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    <DatasetPicker selection={{ ...selection, setId: value => { selection.setId(value); setPreview(null); setJobId('') } }} />
    {job.data && <div className="notice"><Badge value={job.data.status} />{job.data.error || job.data.label}
      {job.data.result.dataset_id ? <Link to={'/datasets/' + job.data.result.dataset_id}>Open output dataset</Link> :
        <Link to={'/jobs?job=' + jobId}>View job</Link>}</div>}
    <Card title={mode === 'cleaning' ? 'Cleaning operations' : 'Transformation sequence'}
      subtitle="Steps run in the order shown." action={can('Analyst') && <Button icon={Plus} disabled={!selection.id} onClick={() => setEdit(-1)}>Add operation</Button>}>
      {operations.length ? <><div className="padded"><TextInput label="Output dataset name" maxLength={120} placeholder="Name the new dataset version" value={name} onChange={setName} /></div>
        <ol className="operation-list">{operations.map((item, index) => <li key={index}><span className="operation-index">{index + 1}</span>
          <div><strong>{labels[item.type]}</strong><small className="mono">{JSON.stringify(item.config)}</small></div>
          <div className="toolbar"><Button icon={ArrowUp} variant="ghost" aria-label="Move step up" disabled={!index} onClick={() => move(index, -1)} />
            <Button icon={ArrowDown} variant="ghost" aria-label="Move step down" disabled={index === operations.length - 1} onClick={() => move(index, 1)} />
            <Button icon={Pencil} variant="ghost" aria-label="Edit step" onClick={() => setEdit(index)} />
            <Button icon={Trash2} variant="ghost" aria-label="Remove step" onClick={() => change(operations.filter((value, position) => index !== position))} /></div>
        </li>)}</ol></> : <Empty title="No operations added" description="Select a dataset and add a processing step." />}
      {operations.some(item => item.type === 'join') && <p className="padded muted">Joins run in the background against the complete input datasets.</p>}
    </Card>
    {preview && <div className="grid-two"><Card title="Before" subtitle={number(preview.sample_size) + ' sampled records'}><Records rows={preview.before} /></Card>
      <Card title="After" subtitle="Preview from the same sample"><Records rows={preview.after} emptyTitle="The operation removed every sampled row" /></Card></div>}
    {edit !== null && <OperationForm mode={mode} operation={operations[edit]} datasets={selection.datasets.data?.items}
      columns={selection.selected.data?.columns.map(column => column.name) || []} onClose={() => setEdit(null)}
      onSave={item => { change(edit < 0 ? [...operations, item] : operations.map((entry, index) => index === edit ? item : entry)); setEdit(null) }} />}
  </>
}

const qualityColumns = [
  { key: 'column', label: 'Column' }, { key: 'kind', label: 'Issue', render: row => rules[row.kind] || row.kind },
  { key: 'affected_records', label: 'Affected records', render: row => number(row.affected_records) },
  { key: 'severity', label: 'Severity', render: row => <Badge value={row.severity} /> },
]

export function QualityDetails({ id }) {
  const { path } = useSession()
  const [page, setPage] = useState(1)
  const result = useData(path('/quality/' + id))
  const errors = useData(path('/quality/' + id + '/errors'), { offset: (page - 1) * 25 })
  const action = useAction()
  return <LoadState request={result}>{report => <>
    <Card title={report.dataset_name + ' quality report'} subtitle={date(report.created_at)}
      action={<Button icon={Download} disabled={!report.metrics.failure_count}
        onClick={() => action.run(() => download(path('/quality/' + id + '/errors.csv'), 'validation-errors.csv'))}>Export errors</Button>}>
      {action.error && <ErrorState error={action.error} />}
      <div className="inline-metrics">
        <div><span>Overall quality</span><b>{percent(report.score)}</b></div>
        {['completeness', 'validity', 'uniqueness', 'consistency', 'accuracy'].map(key => <div key={key}><span>{key}</span><b>{percent(report.metrics[key])}</b></div>)}
      </div>
      <div className="inline-metrics">{[['total_records', 'Total'], ['valid_records', 'Valid'], ['invalid_records', 'Invalid'],
        ['warning_count', 'Warnings'], ['duplicate_count', 'Duplicates']].map(([key, label]) => <div key={key}>
          <span>{label}</span><b>{number(report.metrics[key])}</b></div>)}</div>
      <Table rows={report.issues} columns={qualityColumns} emptyTitle="No rule failures" />
    </Card>
    <Card title="Missing values by column"><Table rows={report.columns} columns={[
      { key: 'name', label: 'Column' }, { key: 'data_type', label: 'Data type' },
      { key: 'missing_count', label: 'Missing values', render: row => number(row.missing_count) },
      { key: 'distinct_count', label: 'Distinct values', render: row => number(row.distinct_count) },
    ]} /></Card>
    <Card title="Invalid records"><LoadState request={errors}>{data => <>
      <Table rows={data.items} emptyTitle="No invalid records found" columns={[
        { key: 'row', label: 'Row' }, { key: 'column', label: 'Column' }, { key: 'value', label: 'Value' },
        { key: 'message', label: 'Issue' }, { key: 'severity', label: 'Severity', render: row => <Badge value={row.severity} /> },
      ]} /><Pagination total={data.total} page={page} limit={25} onChange={setPage} />
    </>}</LoadState></Card>
  </>}</LoadState>
}

export function Quality() {
  const { path } = useSession()
  const [params, setParams] = useSearchParams()
  const [dataset, setDataset] = useState('')
  const [page, setPage] = useState(1)
  const datasets = useReadyDatasets()
  const analytics = useData(path('/analytics'), { days: 30 })
  const quality = useData(path('/quality'), { dataset_id: dataset || undefined, page })
  const report = params.get('report')
  const byId = Object.fromEntries((datasets.data?.items || []).map(item => [item.id, item.name]))

  return <>
    <PageHeader title="Data quality intelligence" description="Trace quality trends, compare datasets, and investigate validation failures.">
      <Link to="/validation" className="btn btn-primary">Run validation</Link>
    </PageHeader>
    {report ? <><Button onClick={() => setParams({})}>Back to quality overview</Button><QualityDetails key={report} id={report} /></> :
      <>
        <Card title="Quality score trends" subtitle="Average validated quality score over the last 30 days">
          <LoadState request={analytics}>{data => data.series.some(item => item.quality != null)
            ? <Trend data={data.series} kind="quality" /> : <Empty title="No quality scores yet" />}</LoadState>
        </Card>
        <Card title="Dataset comparison"><LoadState request={datasets}>{data => <Table rows={data.items} columns={[
          { key: 'name', label: 'Dataset', render: row => <Link to={'/datasets/' + row.id}>{row.name}</Link> },
          ...['completeness', 'uniqueness', 'consistency'].map(key => ({ key, label: key[0].toUpperCase() + key.slice(1), render: row => percent(row.profile[key]) })),
          { key: 'duplicate_count', label: 'Duplicate records', render: row => number(row.profile.duplicate_count) },
        ]} />}</LoadState></Card>
        <Card title="Validation reports" action={<DataSelect optional items={datasets.data?.items} value={dataset}
          onChange={value => { setDataset(value); setPage(1) }} />}>
          <LoadState request={quality}>{data => <><Table rows={data.items} columns={[
            { key: 'dataset_id', label: 'Dataset', render: row => byId[row.dataset_id] || row.dataset_id.slice(0, 8) },
            { key: 'score', label: 'Quality score', render: row => percent(row.score) },
            { key: 'created_at', label: 'Generated at', render: row => date(row.created_at) },
            { key: 'actions', label: '', render: row => <Button onClick={() => setParams({ report: row.id })}>View report</Button> },
          ]} /><Pagination {...data} onChange={setPage} /></>}</LoadState>
        </Card>
      </>}
  </>
}
