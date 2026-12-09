import { cloneElement, isValidElement, useEffect, useId, useRef, useState } from 'react'
import { AlertCircle, Check, ChevronLeft, ChevronRight, Database, LoaderCircle, Search, X } from 'lucide-react'
import { errorMessage } from '../services/api'

const numbers = new Intl.NumberFormat()
export const number = value => value == null ? '—' : numbers.format(value)
export const percent = value => value == null ? '—' : numbers.format(value) + '%'
export const date = value => value ? new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit',
}).format(new Date(value)) : '—'
export const duration = (start, end) => start && end
  ? numbers.format(Math.max(0, (new Date(end) - new Date(start)) / 1000)) + ' s' : '—'

export function Button({ icon: Icon, variant = 'secondary', busy, children, className = '', ...props }) {
  return <button type="button" className={'btn btn-' + variant + ' ' + className}
    {...props} disabled={busy || props.disabled}>
    {busy ? <LoaderCircle size={16} className="spin" /> : Icon && <Icon size={16} />}
    {children}
  </button>
}

export function Badge({ value }) {
  const labels = { pending: 'Queued', success: 'Success', ready: 'Ready', running: 'Running',
    failed: 'Failed', cancelled: 'Cancelled', skipped: 'Skipped' }
  return <span className={'badge badge-' + String(value).toLowerCase()}><i />{labels[value] ?? value ?? '—'}</span>
}

export function PageHeader({ title, description, children }) {
  return <header className="page-heading">
    <div><h1>{title}</h1>{description && <p>{description}</p>}</div>
    {children && <div className="toolbar">{children}</div>}
  </header>
}

export function Card({ title, subtitle, action, children, className = '' }) {
  return <section className={'card ' + className}>
    {(title || action) && <header className="card-heading">
      <div>{title && <h2>{title}</h2>}{subtitle && <p>{subtitle}</p>}</div>{action}
    </header>}
    {children}
  </section>
}

export function Empty({ title = 'No records yet', description, icon: Icon = Database, children }) {
  return <div className="empty"><div className="empty-icon"><Icon size={23} /></div>
    <strong>{title}</strong>{description && <p>{description}</p>}{children}
  </div>
}

export function ErrorState({ error, retry }) {
  return <div className="error-state" role="alert"><AlertCircle size={17} /><span>{typeof error === 'string' ? error : errorMessage(error)}</span>
    {retry && <Button onClick={retry}>Retry</Button>}
  </div>
}

export function LoadState({ request, children, emptyTitle }) {
  if (request.loading) return <div className="skeleton" role="status" aria-label="Loading"><i /><i /><i /></div>
  if (request.error) return <ErrorState error={request.error} retry={request.reload} />
  if (request.data == null) return <Empty title={emptyTitle} />
  return children(request.data)
}

export function Table({ columns, rows, emptyTitle, emptyDescription, rowKey = 'id' }) {
  if (!rows?.length) return <Empty title={emptyTitle} description={emptyDescription} />
  return <div className="table-scroll"><table>
    <thead><tr>{columns.map(column => <th key={column.key} scope="col">{column.label}</th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={String(row[rowKey] ?? '') + ':' + index}>
      {columns.map(column => <td key={column.key} className={column.className}>{column.render
        ? column.render(row, index) : String(row[column.key] ?? '—')}</td>)}
    </tr>)}</tbody>
  </table></div>
}

export function SearchBox({ value, onChange, placeholder = 'Search…' }) {
  return <label className="search"><Search size={16} />
    <input aria-label={placeholder} placeholder={placeholder} value={value} onChange={event => onChange(event.target.value)} />
  </label>
}

export function Pagination({ page, total, limit, onChange }) {
  const pages = Math.max(1, Math.ceil(total / limit))
  return <div className="pagination"><span>{number(total)} {total === 1 ? 'result' : 'results'}</span>
    <div className="toolbar"><Button icon={ChevronLeft} aria-label="Previous page" disabled={page <= 1} onClick={() => onChange(page - 1)} />
      <span>Page {page} of {pages}</span>
      <Button icon={ChevronRight} aria-label="Next page" disabled={page >= pages} onClick={() => onChange(page + 1)} /></div>
  </div>
}

export function Field({ label, error, hint, children }) {
  const id = useId()
  const field = isValidElement(children) && ['input', 'select', 'textarea'].includes(children.type)
    ? cloneElement(children, { 'aria-labelledby': id, 'aria-describedby': error || hint ? id + '-help' : undefined })
    : children
  return <label className="field"><span id={id}>{label}</span>{field}
    {error ? <small id={id + '-help'} className="field-error" role="alert">{error}</small>
      : hint && <small id={id + '-help'}>{hint}</small>}
  </label>
}

export function Modal({ title, description, onClose, children, wide = false }) {
  const dialog = useRef(null)
  const titleId = useId()
  useEffect(() => {
    dialog.current.showModal()
  }, [])
  return <dialog ref={dialog} aria-labelledby={titleId} className={wide ? 'modal-wide' : ''} onCancel={event => { event.preventDefault(); onClose() }}>
    <div className="dialog-head"><div><h2 id={titleId}>{title}</h2>{description && <p>{description}</p>}</div>
      <Button variant="ghost" icon={X} onClick={onClose} aria-label="Close dialog" /></div>
    <div className="dialog-body">{children}</div>
  </dialog>
}

export function Confirm({ title, description, action = 'Delete', onConfirm, onClose }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  async function confirm() {
    setBusy(true)
    try { await onConfirm(); onClose() } catch (failure) { setError(failure) } finally { setBusy(false) }
  }
  return <Modal title={title} description={description} onClose={onClose}>
    {error && <ErrorState error={error} />}
    <div className="dialog-actions"><Button onClick={onClose}>Cancel</Button><Button variant="danger" busy={busy} onClick={confirm}>{action}</Button></div>
  </Modal>
}

export function Toast({ message, dismiss }) {
  useEffect(() => {
    if (!message) return
    const timeout = setTimeout(dismiss, 5000)
    return () => clearTimeout(timeout)
  }, [message, dismiss])
  return message && <div className="toast" role="status"><Check size={18} />{message}
    <Button icon={X} variant="ghost" onClick={dismiss} aria-label="Dismiss notification" /></div>
}

export function Tabs({ items, value, onChange }) {
  return <div className="tabs" aria-label="Sections">{items.map(item => <button type="button" key={item.id}
    className={value === item.id ? 'active' : ''} aria-pressed={value === item.id}
    onClick={() => onChange(item.id)}>{item.label}</button>)}</div>
}
