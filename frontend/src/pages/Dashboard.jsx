import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Activity, CircleCheck, CircleX, Database, Download, GitBranch, RefreshCw, ShieldCheck } from 'lucide-react'
import { Area, AreaChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Badge, Button, Card, date, duration, Empty, ErrorState, LoadState, number, PageHeader, percent, Table } from '../components/UI'
import { useSession } from '../context/Session'
import { useAction } from '../hooks/useAction'
import { useData } from '../hooks/useData'
import { post } from '../services/api'

export const runColumns = [
  { key: 'pipeline_name', label: 'Pipeline name', render: row => <strong>{row.pipeline_name}</strong> },
  { key: 'records', label: 'Records', render: row => number(row.records) },
  { key: 'duration', label: 'Duration', render: row => duration(row.started_at, row.completed_at) },
  { key: 'status', label: 'Status', render: row => <Badge value={row.status} /> },
  { key: 'started_at', label: 'Started at', render: row => date(row.started_at) },
]

const colors = { success: '#16a34a', failed: '#dc2626', running: '#635bff', pending: '#f59e0b', cancelled: '#94a3b8' }
const metrics = [
  ['datasets', 'Total datasets', Database, 'indigo'], ['pipelines', 'Total pipelines', GitBranch, 'indigo'],
  ['successful_runs', 'Successful runs', CircleCheck, 'green'], ['failed_runs', 'Failed runs', CircleX, 'red'],
  ['records', 'Records processed', Activity, 'blue'], ['quality_score', 'Avg. quality score', ShieldCheck, 'amber'],
]
const day = value => value.slice(5).replace('-', '/')
const axis = { fill: '#64748b', fontSize: 11 }

export function Trend({ data, kind }) {
  const config = { executions: ['success', 'failed'], quality: ['quality'], volume: ['records'] }
  const keys = config[kind]
  const Chart = kind === 'volume' ? AreaChart : LineChart
  return <div className="chart"><ResponsiveContainer width="100%" height="100%">
    <Chart data={data} margin={{ top: 10, right: 7, bottom: 0, left: -8 }}>
      <CartesianGrid vertical={false} stroke="#edf2f7" strokeDasharray="4 4" />
      <XAxis dataKey="date" tickFormatter={day} tick={axis} axisLine={false} tickLine={false} minTickGap={30} />
      <YAxis tick={axis} axisLine={false} tickLine={false} domain={kind === 'quality' ? [0, 100] : [0, 'auto']} allowDecimals={kind === 'quality'} />
      <Tooltip labelFormatter={day} contentStyle={{ border: '1px solid #e2e8f0', borderRadius: 8, fontSize: 12 }} />
      {kind === 'volume' ? <Area isAnimationActive={false} type="monotone" dataKey="records" name="Records" stroke="#635bff" strokeWidth={2} fill="#ede9ff" />
        : keys.map(key => <Line isAnimationActive={false} key={key} type="monotone" dataKey={key}
          name={{ success: 'Successful', failed: 'Failed', quality: 'Quality score' }[key]}
          stroke={{ success: '#635bff', failed: '#dc2626', quality: '#4338ca' }[key]} strokeWidth={2.4}
          dot={kind === 'quality' ? { r: 2.5 } : false} connectNulls={kind === 'quality'} />)}
    </Chart>
  </ResponsiveContainer></div>
}

export function Dashboard() {
  const { user, path, can } = useSession()
  const [days, setDays] = useState(30)
  const result = useData(path('/analytics'), { days })
  const action = useAction()
  const hour = new Date().getHours()
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'

  return <>
    <PageHeader title={greeting + ', ' + user.name.split(' ')[0]} description="Here’s what’s happening across your data operations.">
      <select aria-label="Date range" value={days} onChange={event => setDays(Number(event.target.value))}>
        {[7, 30, 90].map(value => <option value={value} key={value}>Last {value} days</option>)}
      </select>
      <Button icon={RefreshCw} onClick={result.reload}>Refresh</Button>
      {can('Analyst') && <Button icon={Download} variant="primary" busy={action.busy}
        onClick={() => action.run(() => post(path('/reports'), { name: 'Pipeline performance', kind: 'performance', format: 'csv', days }), 'Report queued in Reports')}>Export report</Button>}
    </PageHeader>
    {action.error && <ErrorState error={action.error} />}
    <LoadState request={result}>{data => <>
      <div className="metrics">{metrics.map(([key, label, Icon, tone]) => <Card key={key} className="metric">
        <div><span>{label}</span><span className={'metric-icon tone-' + tone}><Icon size={17} /></span></div>
        <b>{key === 'quality_score' ? percent(data[key]) : number(data[key])}</b>
        <small>{key === 'datasets' || key === 'pipelines' ? 'Workspace total' : 'Last ' + days + ' days'}</small>
      </Card>)}</div>
      <div className="grid-two grid-charts">
        <Card title="Pipeline execution overview" subtitle="Successful and failed runs by day"
          action={<div className="legend"><span><i style={{ background: '#635bff' }} />Successful</span><span><i style={{ background: '#dc2626' }} />Failed</span></div>}>
          <Trend kind="executions" data={data.series} />
        </Card>
        <Card title="Data processing volume" subtitle="Records processed per day"><Trend kind="volume" data={data.series} /></Card>
        <Card title="Data quality trends" subtitle="Average quality score by day">
          {data.series.some(point => point.quality != null) ? <Trend kind="quality" data={data.series} /> :
            <Empty title="Run a dataset validation to start a trend" icon={ShieldCheck}><Link to="/validation">Go to data validation</Link></Empty>}
        </Card>
        <Card title="Pipeline status distribution" subtitle={'Runs in the last ' + days + ' days'}>
          <Distribution status={data.status} />
        </Card>
      </div>
      <div className="dashboard-bottom">
        <Card title="Recent pipeline runs" action={<Link to="/runs">View all runs</Link>}><Table columns={runColumns} rows={data.recent_runs}
          emptyTitle="No pipeline runs yet" emptyDescription="Create and run a pipeline to populate execution history." /></Card>
        <Card title="Recent activity">{data.activity.length ? <ul className="activity-list">{data.activity.map(item =>
          <li key={item.id}><span className="metric-icon tone-indigo"><Activity size={15} /></span><div>
          <strong>{item.action.replaceAll('_', ' ').replace('.', ' ')}</strong><small>{date(item.created_at)}</small></div></li>)}</ul> :
          <Empty title="No activity yet" />}</Card>
      </div>
    </>}</LoadState>
  </>
}

function Distribution({ status }) {
  const data = Object.entries(status).map(([name, values]) => ({ name, count: values.count }))
  if (!data.length) return <Empty title="No runs in this date range" icon={GitBranch} />
  return <div className="distribution"><div className="donut"><ResponsiveContainer width="100%" height="100%">
    <PieChart><Pie isAnimationActive={false} data={data} dataKey="count" nameKey="name" innerRadius="58%" outerRadius="82%" paddingAngle={4}>
      {data.map(item => <Cell key={item.name} fill={colors[item.name]} />)}
    </Pie><Tooltip /></PieChart>
  </ResponsiveContainer></div><div className="legend stacked">{data.map(item =>
    <span key={item.name}><i style={{ background: colors[item.name] }} /><Badge value={item.name} /><strong>{number(item.count)}</strong></span>)}</div></div>
}
