import { useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { addEdge, Background, Controls, Handle, Position, ReactFlow, useEdgesState, useNodesState } from '@xyflow/react'
import { CircleCheck, Database, Download, FileCheck2, GitBranch, Layers3, Pencil, Play, Plus, Save, Sparkles,
  Trash2, Upload, WandSparkles } from 'lucide-react'
import { Badge, Button, Card, Confirm, date, Empty, ErrorState, Field, LoadState, PageHeader, Pagination,
  SearchBox, Table } from '../components/UI'
import { useSession } from '../context/Session'
import { useAction } from '../hooks/useAction'
import { useData } from '../hooks/useData'
import { api, post } from '../services/api'
import { useReadyDatasets } from './Datasets'
import '@xyflow/react/dist/style.css'

const kinds = {
  source: ['Data source', Database], validation: ['Validation', FileCheck2], cleaning: ['Cleaning', Sparkles],
  transformation: ['Transformation', WandSparkles], aggregation: ['Aggregation', Layers3], destination: ['Destination', Download],
}
const defaults = {
  source: {}, validation: { reject_errors: true, rules: [] },
  cleaning: { operations: [{ type: 'deduplicate', config: {} }] },
  transformation: { operations: [{ type: 'calculate', config: { target: 'revenue', expression: 'quantity * price' } }] },
  aggregation: { operations: [{ type: 'group', config: { columns: ['category'], aggregations: [{ function: 'count', target: 'records' }] } }] },
  destination: { name: '', type: 'workspace' },
}

export function Pipelines() {
  const { path, can } = useSession()
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState(null)
  const action = useAction()
  const navigate = useNavigate()
  const result = useData(path('/pipelines'), { search, page })
  async function run(id) {
    const run = await action.run(() => post(path('/pipelines/' + id + '/runs')), 'Pipeline run queued')
    if (run) navigate('/runs?run=' + run.id)
  }
  return <>
    <PageHeader title="ETL pipelines" description="Build, schedule, and execute repeatable data workflows.">
      {can('Data Engineer') && <><Link className="btn btn-secondary" to="/pipelines/new?import=1"><Upload size={16} />Import pipeline</Link>
        <Link className="btn btn-primary" to="/pipelines/new"><Plus size={16} />Create pipeline</Link></>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    <Card>
      <div className="filterbar"><SearchBox value={search} placeholder="Search pipelines…" onChange={value => { setSearch(value); setPage(1) }} /></div>
      <LoadState request={result}>{data => <><Table rows={data.items} emptyTitle="No pipelines found"
        emptyDescription="Create a pipeline and connect a source to a destination." columns={[
          { key: 'name', label: 'Pipeline name', render: row => <Link className="dataset-link" to={'/pipelines/' + row.id}>
            <span className="metric-icon tone-indigo"><GitBranch size={16} /></span>
            <span><strong>{row.name}</strong>{row.description && <small>{row.description}</small>}</span></Link> },
          { key: 'stages', label: 'Nodes', render: row => row.workflow.nodes.length },
          { key: 'schedule', label: 'Schedule', render: row => row.schedule ? <code>{row.schedule}</code> : 'Manual' },
          { key: 'next_run_at', label: 'Next run', render: row => date(row.next_run_at) },
          { key: 'status', label: 'Status', render: row => <Badge value={row.schedule ? 'Scheduled' : 'On demand'} /> },
          { key: 'actions', label: '', render: row => <div className="toolbar">
            <Link className="btn btn-ghost" aria-label={'Open ' + row.name} to={'/pipelines/' + row.id}><Pencil size={16} /></Link>
            {can('Data Engineer') && <><Button icon={Play} variant="ghost" busy={action.busy} aria-label={'Run ' + row.name} onClick={() => run(row.id)} />
              <Button icon={Trash2} variant="ghost" aria-label={'Delete ' + row.name} onClick={() => setSelected(row)} /></>}
          </div> },
        ]} /><Pagination {...data} onChange={setPage} /></>}</LoadState>
    </Card>
    {selected && <Confirm title={'Delete ' + selected.name + '?'} description="Scheduled runs will stop. Previous runs remain available."
      onClose={() => setSelected(null)} onConfirm={async () => { await api.delete(path('/pipelines/' + selected.id)); result.reload() }} />}
  </>
}

function WorkflowNode({ data, selected }) {
  const [label, Icon] = kinds[data.kind]
  const title = data.title
  return <div className={'workflow-node' + (selected ? ' workflow-selected' : '')}>
    {data.kind !== 'source' && <Handle type="target" position={Position.Left} />}
    <span className="metric-icon tone-indigo"><Icon size={16} /></span>
    <div><strong>{label}</strong>{title && <small>{title}</small>}</div>
    {data.kind !== 'destination' && <Handle type="source" position={Position.Right} />}
  </div>
}
const nodeTypes = { stage: WorkflowNode }

function edgeId(source, target) { return source + ':' + target }
function flow(workflow) {
  const nodes = workflow.nodes.map(node => ({
    id: node.id, type: 'stage', position: { x: node.x || 0, y: node.y || 0 },
    data: { kind: node.type, config: node.config, title: node.config.name },
  }))
  const edges = workflow.edges.map(edge => ({ ...edge, id: edgeId(edge.source, edge.target) }))
  return [nodes, edges]
}

export function PipelineBuilder() {
  const { pipelineId } = useParams()
  const { path } = useSession()
  const existing = Boolean(pipelineId)
  const result = useData(existing ? path('/pipelines/' + pipelineId) : null)
  if (existing) return <LoadState request={result}>{item => <Builder key={item.id} record={item} />}</LoadState>
  return <Builder />
}

function Builder({ record }) {
  const { path, can } = useSession()
  const editable = can('Data Engineer')
  const navigate = useNavigate()
  const [name, setName] = useState(record?.name || '')
  const [description, setDescription] = useState(record?.description || '')
  const [schedule, setSchedule] = useState(record?.schedule || '')
  const [selection, setSelection] = useState(null)
  const [validated, setValidated] = useState(false)
  const [localError, setLocalError] = useState('')
  const [link, setLink] = useState({ source: '', target: '' })
  const [showImport, setShowImport] = useState(new URLSearchParams(window.location.search).has('import'))
  const [raw, setRaw] = useState('')
  const readyDatasets = useReadyDatasets()
  const sources = useData(path('/sources'))
  const datasets = readyDatasets.data?.items || []
  const [startNodes, startEdges] = useMemo(() => flow(record?.workflow || { nodes: [], edges: [] }), [record])
  const [nodes, setNodes, changeNodes] = useNodesState(startNodes)
  const [edges, setEdges, changeEdges] = useEdgesState(startEdges)
  const action = useAction()
  const selected = nodes.find(node => node.id === selection)
  const workflow = { nodes: nodes.map(node => ({
    id: node.id, type: node.data.kind, x: node.position.x, y: node.position.y, config: node.data.config,
  })), edges: edges.map(edge => ({ source: edge.source, target: edge.target })) }

  function add(kind) {
    const id = 'node-' + crypto.randomUUID().slice(0, 12)
    setNodes(list => [...list, { id, type: 'stage', position: { x: list.length % 3 * 215, y: Math.floor(list.length / 3) * 120 },
      data: { kind, config: structuredClone(defaults[kind]), title: '' } }])
    setSelection(id)
    setValidated(false)
  }
  function update(config) {
    setNodes(list => list.map(node => node.id === selection ? { ...node, data: { ...node.data, config,
      title: config.name || datasets.find(item => item.id === config.dataset_id)?.name ||
      sources.data?.find(item => item.id === config.source_id)?.name } } : node))
    setValidated(false)
  }
  function connect(connection) {
    if (!editable || !connection.source || !connection.target || connection.source === connection.target) return
    setEdges(list => addEdge({ id: edgeId(connection.source, connection.target), ...connection }, list))
    setValidated(false)
  }
  function remove() {
    setNodes(list => list.filter(node => node.id !== selection))
    setEdges(list => list.filter(edge => edge.source !== selection && edge.target !== selection))
    setSelection(null)
    setValidated(false)
  }
  function importWorkflow() {
    try {
      const data = JSON.parse(raw)
      const graph = data.workflow || data
      if (!Array.isArray(graph.nodes) || !Array.isArray(graph.edges) ||
          graph.nodes.some(node => !kinds[node.type] || typeof node.id !== 'string' || !node.config)
          || graph.edges.some(edge => !edge.source || !edge.target)) throw new Error('Choose a DataForge workflow with nodes and edges.')
      const [entries, connections] = flow(graph)
      setNodes(entries)
      setEdges(connections)
      if (data.name) setName(data.name)
      if (data.description) setDescription(data.description)
      if (data.schedule) setSchedule(data.schedule)
      setSelection(null)
      setShowImport(false)
      setLocalError('')
      setValidated(false)
    } catch (failure) { setLocalError(failure.message) }
  }
  async function save() {
    if (!name.trim()) { setLocalError('Enter a pipeline name.'); return }
    setLocalError('')
    const payload = { name: name.trim(), description, schedule: schedule.trim() || null, workflow }
    const result = await action.run(async () => record
      ? (await api.put(path('/pipelines/' + record.id), payload)).data
      : post(path('/pipelines'), payload), 'Pipeline saved')
    if (result) { setValidated(true); if (!record) navigate('/pipelines/' + result.id, { replace: true }) }
  }
  return <>
    <PageHeader title="Visual workflow builder" description={record ? record.name : 'Connect stages to define the execution order.'}>
      {editable && <>
        <Button icon={CircleCheck} disabled={!nodes.length} busy={action.busy} onClick={async () => {
          setValidated(false)
          const result = await action.run(() => post(path('/pipelines/validate'), workflow), 'Workflow is valid')
          if (result) setValidated(true)
        }}>Validate pipeline</Button>
        <Button icon={Save} variant="primary" busy={action.busy} onClick={save}>{record ? 'Save changes' : 'Save pipeline'}</Button>
        {record && <Button icon={Play} busy={action.busy} onClick={async () => {
          const run = await action.run(() => post(path('/pipelines/' + record.id + '/runs')), 'Saved pipeline queued')
          if (run) navigate('/runs?run=' + run.id)
        }}>Run saved pipeline</Button>}
      </>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    {localError && <ErrorState error={localError} />}
    <Card className="padded">
      <div className="form-grid">
        <Field label="Pipeline name"><input value={name} maxLength={120} onChange={event => setName(event.target.value)} disabled={!editable} /></Field>
        <Field label="Schedule (UTC cron)" hint="Leave blank for manual runs. Example: 0 6 * * *"><input className="mono" maxLength={120} value={schedule}
          onChange={event => setSchedule(event.target.value)} disabled={!editable} /></Field>
        <Field label="Description"><input value={description} maxLength={2000} onChange={event => setDescription(event.target.value)} disabled={!editable} /></Field>
      </div>
    </Card>
    {editable && showImport && <Card title="Import workflow"><div className="padded stack">
      <Field label="Workflow JSON"><textarea className="mono" rows={8} value={raw} onChange={event => setRaw(event.target.value)} /></Field>
      <div className="toolbar"><Button onClick={importWorkflow} variant="primary" disabled={!raw.trim()}>Load workflow</Button><Button onClick={() => setShowImport(false)}>Cancel</Button></div>
    </div></Card>}
    <div className="builder-layout">
      <Card className="builder-canvas">
        {editable && <div className="node-palette">{Object.entries(kinds).map(([kind, [label, Icon]]) =>
          <Button key={kind} icon={Icon} onClick={() => add(kind)}>{label}</Button>)}</div>}
        <div className="flow"><ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} nodesDraggable={editable}
          nodesConnectable={editable} elementsSelectable onNodesChange={changes => { changeNodes(changes); if (changes.some(change => change.type === 'remove')) setValidated(false) }}
          onEdgesChange={changes => { changeEdges(changes); if (changes.some(change => change.type === 'remove')) setValidated(false) }}
          onConnect={connect} onNodeClick={(_, node) => setSelection(node.id)} fitView fitViewOptions={{ maxZoom: 1 }} deleteKeyCode={editable ? ['Backspace', 'Delete'] : null}>
          <Background color="#dce3ef" gap={18} /><Controls showInteractive={editable} />
        </ReactFlow>
        {!nodes.length && <div className="flow-empty"><Empty icon={GitBranch} title="Add your first node" description="Start with a data source and connect it to a destination." /></div>}</div>
        {editable && nodes.length > 1 && <div className="filterbar">
          <select aria-label="Connect from" value={link.source} onChange={event => setLink({ ...link, source: event.target.value })}><option value="">From node</option>
            {nodes.filter(node => node.data.kind !== 'destination').map(node => <option key={node.id} value={node.id}>{kinds[node.data.kind][0]} · {node.id.slice(-4)}</option>)}</select>
          <select aria-label="Connect to" value={link.target} onChange={event => setLink({ ...link, target: event.target.value })}><option value="">To node</option>
            {nodes.filter(node => node.data.kind !== 'source').map(node => <option key={node.id} value={node.id}>{kinds[node.data.kind][0]} · {node.id.slice(-4)}</option>)}</select>
          <Button disabled={!link.source || !link.target || link.source === link.target} onClick={() => { connect(link); setLink({ source: '', target: '' }) }}>Connect nodes</Button>
        </div>}
      </Card>
      <Card title={selected ? 'Node: ' + kinds[selected.data.kind][0] : 'Node configuration'}
        action={validated && <Badge value="ready" />}>
        {selected ? <Config key={selected.id} node={selected} onChange={update} editable={editable}
          datasets={datasets} sources={sources.data || []} onRemove={remove} /> :
          <Empty title="Select a node" description="Configure a stage in the workflow canvas." icon={Layers3} />}
      </Card>
    </div>
  </>
}

function Config({ node, onChange, editable, datasets, sources, onRemove }) {
  const kind = node.data.kind
  const config = node.data.config
  const [raw, setRaw] = useState(JSON.stringify(config, null, 2))
  const [error, setError] = useState('')
  return <div className="padded stack">
    {kind === 'source' && <Field label="Source dataset or connector"><select disabled={!editable}
      value={config.dataset_id ? 'dataset:' + config.dataset_id : config.source_id ? 'source:' + config.source_id : ''}
      onChange={event => {
        const [type, id] = event.target.value.split(':')
        onChange(id ? { [type + '_id']: id } : {})
      }}>
      <option value="">Select an input</option>
      <optgroup label="Datasets">{datasets.map(item => <option key={item.id} value={'dataset:' + item.id}>{item.name}</option>)}</optgroup>
      <optgroup label="Connected sources">{sources.map(item => <option key={item.id} value={'source:' + item.id}>{item.name}</option>)}</optgroup>
    </select></Field>}
    {kind === 'destination' && <Field label="Output dataset name" hint="Output is saved into this workspace."><input disabled={!editable}
      value={config.name || ''} maxLength={120} onChange={event => onChange({ ...config, name: event.target.value })} /></Field>}
    {!['source', 'destination'].includes(kind) && <>
      <Field label="Node configuration (JSON)" hint={kind === 'validation' ? 'An empty rules list uses the source dataset’s rules.' : 'Operations run in the order listed.'}>
        <textarea className="mono" readOnly={!editable} rows={10} value={raw} onChange={event => setRaw(event.target.value)} /></Field>
      {error && <ErrorState error={error} />}
      {editable && <Button onClick={() => {
        try {
          const parsed = JSON.parse(raw)
          if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') throw new Error('Enter a JSON object.')
          onChange(parsed); setError('')
        } catch (failure) { setError(failure.message) }
      }}>Apply node config</Button>}
    </>}
    {editable && <Button icon={Trash2} variant="ghost" onClick={onRemove}>Remove node</Button>}
  </div>
}
