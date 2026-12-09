import { lazy } from 'react'
import { Link, Navigate, Route, Routes } from 'react-router-dom'
import { Empty, ErrorState } from './components/UI'
import { useSession } from './context/Session'
import { Shell } from './layouts/Shell'
import { Auth, Onboarding } from './pages/Auth'

function page(load, name) {
  return lazy(() => load().then(module => ({ default: module[name] })))
}

const admin = () => import('./pages/Admin')
const datasets = () => import('./pages/Datasets')
const pipelines = () => import('./pages/Pipelines')
const processing = () => import('./pages/Processing')
const Dashboard = page(() => import('./pages/Dashboard'), 'Dashboard')
const DatasetDetail = page(datasets, 'DatasetDetail')
const Datasets = page(datasets, 'Datasets')
const Sources = page(() => import('./pages/Sources'), 'Sources')
const Pipelines = page(pipelines, 'Pipelines')
const PipelineBuilder = page(pipelines, 'PipelineBuilder')
const Monitoring = page(() => import('./pages/Monitoring'), 'Monitoring')
const Quality = page(processing, 'Quality')
const Studio = page(processing, 'Studio')
const Validation = page(processing, 'Validation')
const Reports = page(() => import('./pages/Reports'), 'Reports')
const Documentation = page(admin, 'Documentation')
const Keys = page(admin, 'Keys')
const SettingsPage = page(admin, 'SettingsPage')
const Team = page(admin, 'Team')

export function App() {
  const { loading, user, workspaces, workspaceError, reload } = useSession()
  const starting = <main className="auth-page"><div className="skeleton" role="status" aria-label="Loading DataForge"><i /><i /><i /></div></main>
  if (loading) return starting
  const workspace = !user ? <Navigate to="/login" replace /> :
    workspaceError ? <main className="auth-page"><ErrorState error={workspaceError} retry={reload} /></main> :
    workspaces == null ? starting : workspaces.length === 0 ? <Onboarding /> : <Shell />

  return <Routes>
    {['login', 'register', 'forgot-password', 'reset-password'].map(mode =>
      <Route key={mode} path={'/' + mode} element={<Auth key={mode} mode={mode} />} />)}
    <Route element={workspace}>
      <Route index element={<Dashboard />} />
      <Route path="datasets" element={<Datasets />} />
      <Route path="datasets/:datasetId" element={<DatasetDetail />} />
      <Route path="sources" element={<Sources />} />
      <Route path="pipelines" element={<Pipelines />} />
      <Route path="pipelines/new" element={<PipelineBuilder key="new" />} />
      <Route path="pipelines/:pipelineId" element={<PipelineBuilder key="existing" />} />
      <Route path="runs" element={<Monitoring key="runs" mode="runs" />} />
      <Route path="validation" element={<Validation />} />
      <Route path="cleaning" element={<Studio key="cleaning" mode="cleaning" />} />
      <Route path="transformations" element={<Studio key="transformation" mode="transformation" />} />
      <Route path="quality" element={<Quality />} />
      <Route path="jobs" element={<Monitoring key="jobs" mode="jobs" />} />
      <Route path="history" element={<Monitoring key="history" mode="history" />} />
      <Route path="reports" element={<Reports />} />
      <Route path="keys" element={<Keys />} />
      <Route path="team" element={<Team />} />
      <Route path="settings" element={<SettingsPage />} />
      <Route path="documentation" element={<Documentation />} />
      <Route path="*" element={<Empty title="Page not found"><Link to="/">Back to overview</Link></Empty>} />
    </Route>
  </Routes>
}
