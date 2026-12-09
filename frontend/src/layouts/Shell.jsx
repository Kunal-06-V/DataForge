import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Activity, Bell, BookOpen, ChartNoAxesCombined, ChevronRight, CircleHelp, Clock3, Database, FileCheck2,
  FileText, GitBranch, KeyRound, LayoutDashboard, LogOut, Menu, PanelLeftClose, Plug,
  Plus, Search, Settings, ShieldCheck, Sparkles, Users, WandSparkles, X } from 'lucide-react'
import { Button, date, Empty, ErrorState, Modal, SearchBox } from '../components/UI'
import { useSession } from '../context/Session'
import { useData } from '../hooks/useData'
import { post, signOut } from '../services/api'
import { Brand, WorkspaceForm } from '../pages/Auth'

const groups = [
  ['Workspace', [['Overview', '/', LayoutDashboard], ['Datasets', '/datasets', Database], ['Data sources', '/sources', Plug],
    ['Pipelines', '/pipelines', GitBranch], ['Pipeline runs', '/runs', Clock3]]],
  ['Data operations', [['Data validation', '/validation', FileCheck2], ['Data cleaning', '/cleaning', Sparkles],
    ['Transformations', '/transformations', WandSparkles], ['Data quality', '/quality', ShieldCheck]]],
  ['Monitoring', [['Job monitor', '/jobs', Activity], ['Execution history', '/history', ChartNoAxesCombined], ['Reports', '/reports', FileText]]],
  ['Administration', [['API keys', '/keys', KeyRound], ['Team management', '/team', Users],
    ['Settings', '/settings', Settings], ['Documentation', '/documentation', BookOpen]]],
]
const destinations = groups.flatMap(([, links]) => links)

export function Shell() {
  const { workspace, workspaces, select, user, path } = useSession()
  const navigate = useNavigate()
  const location = useLocation()
  const [collapse, setCollapse] = useState(false)
  const [drawer, setDrawer] = useState(false)
  const [popover, setPopover] = useState('')
  const [modal, setModal] = useState('')
  const [search, setSearch] = useState('')
  const [error, setError] = useState(null)
  const notifications = useData(path('/notifications'), undefined, 20000)
  const unread = notifications.data?.filter(item => !item.read_at).length || 0
  const current = destinations.find(([, url]) => url === location.pathname) ||
    destinations.find(([, url]) => url !== '/' && location.pathname.startsWith(url + '/'))
  const initials = user.name.split(/\s+/).slice(0, 2).map(part => part[0]).join('').toUpperCase()

  useEffect(() => {
    function shortcut(event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setModal('search')
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [])

  function closeNavigation() { setDrawer(false); setPopover('') }
  function command() { setSearch(''); setModal('search'); setPopover('') }
  async function readNotifications() {
    try { await post(path('/notifications/read')); notifications.reload() } catch (failure) { setError(failure) }
  }
  async function logout() {
    try { await signOut(); navigate('/login') } catch (failure) { setError(failure) }
  }

  return <div className={'app-shell' + (collapse ? ' shell-collapsed' : '')}>
    {drawer && <button className="drawer-backdrop" aria-label="Close navigation" onClick={closeNavigation} />}
    <aside className={'sidebar' + (drawer ? ' sidebar-open' : '')}>
      <div className="sidebar-top"><Link to="/" aria-label="DataForge overview" onClick={closeNavigation}><Brand /></Link>
        <Button className="collapse-toggle" variant="ghost" icon={PanelLeftClose} aria-label={collapse ? 'Expand sidebar' : 'Collapse sidebar'} onClick={() => setCollapse(!collapse)} />
        <Button className="drawer-close" variant="ghost" icon={X} aria-label="Close navigation" onClick={closeNavigation} />
      </div>
      <div className="workspace-control">
        <span className="workspace-avatar">{workspace.name.slice(0, 1).toUpperCase()}</span>
        <select value={workspace.id} aria-label="Workspace" onChange={event => {
          if (event.target.value === 'new') setModal('workspace')
          else { select(event.target.value); navigate('/'); closeNavigation() }
        }}>
          {workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          <option value="new">+ Create workspace</option>
        </select>
      </div>
      <nav aria-label="Main navigation">{groups.map(([group, links]) => <div className="nav-group" key={group}>
        <div className="nav-label">{group}</div>
        {links.map(([label, url, Icon]) => <NavLink to={url} key={url} end={url === '/' || url === '/pipelines'} title={label}
          onClick={closeNavigation} className={({ isActive }) => 'nav-item' + (isActive ? ' active' : '')}>
          <Icon size={18} /><span>{label}</span>
        </NavLink>)}
      </div>)}</nav>
      <div className="sidebar-bottom"><Link to="/documentation"><CircleHelp size={16} /><span>Help &amp; documentation</span></Link></div>
    </aside>
    <div className="workbench"><header className="topbar">
      <div className="toolbar"><Button className="menu-toggle" icon={Menu} variant="ghost" aria-label="Open navigation" onClick={() => setDrawer(true)} />
        <div className="breadcrumbs"><Link to="/">{workspace.name}</Link><ChevronRight size={14} /><span>{current?.[0] || 'Workspace'}</span></div></div>
      <div className="top-actions">
        <button className="command-trigger" onClick={command} type="button" aria-label="Search workspace"><Search size={16} /><span>Search anything…</span><kbd>Ctrl K</kbd></button>
        <div className="popover-anchor"><Button icon={Bell} variant="ghost" aria-label="Notifications" aria-expanded={popover === 'notifications'} onClick={() => setPopover(popover === 'notifications' ? '' : 'notifications')} />
          {!!unread && <i className="unread-dot" />}
          {popover === 'notifications' && <div className="popover notifications"><div className="dialog-head"><h2>Notifications</h2>
            <Button variant="ghost" disabled={!unread} onClick={readNotifications}>Mark all read</Button></div>
            {!notifications.data?.length ? <Empty title="No notifications" icon={Bell} /> : notifications.data.map(item => <div className="notification" key={item.id}>
              <strong>{item.title}</strong><p>{item.body}</p><small>{date(item.created_at)}</small>
            </div>)}
          </div>}
        </div>
        <div className="popover-anchor"><button className="avatar" aria-label="Account menu" aria-expanded={popover === 'profile'} type="button"
          onClick={() => setPopover(popover === 'profile' ? '' : 'profile')}>{initials}</button>
          {popover === 'profile' && <div className="popover profile-menu">
            <div><strong>{user.name}</strong><small>{user.email}</small></div>
            <Link to="/settings" onClick={closeNavigation}><Settings size={16} />Account settings</Link>
            <button onClick={() => { setPopover(''); setModal('workspace') }}><Plus size={16} />Create workspace</button>
            <button onClick={logout}><LogOut size={16} />Sign out</button>
          </div>}
        </div>
      </div>
    </header>
    <main className="page" id="content">{error && <ErrorState error={error} />}<Suspense fallback={<div className="skeleton" role="status" aria-label="Loading page"><i /><i /><i /></div>}><Outlet key={workspace.id} /></Suspense></main></div>
    {modal === 'workspace' && <Modal title="Create workspace" onClose={() => setModal('')}>
      <WorkspaceForm onSuccess={() => { setModal(''); navigate('/') }} />
    </Modal>}
    {modal === 'search' && <Modal title="Go to a page" onClose={() => setModal('')}>
      <SearchBox value={search} onChange={setSearch} placeholder="Find a workspace page" />
      <div className="command-results">{destinations.filter(([label]) => label.toLowerCase().includes(search.toLowerCase())).map(([label, url, Icon]) =>
        <Link key={url} to={url} onClick={() => setModal('')}><Icon size={16} />{label}<ChevronRight size={14} /></Link>)}</div>
      {search && <Link className="small-link" to={'/datasets?q=' + encodeURIComponent(search)} onClick={() => setModal('')}>Search datasets for “{search}”</Link>}
    </Modal>}
  </div>
}
