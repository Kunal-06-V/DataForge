import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { Badge, Confirm, Pagination, Table } from '../src/components/UI'
import { Auth } from '../src/pages/Auth'

vi.mock('../src/context/Session', () => ({ useSession: () => ({ user: null }) }))
afterEach(cleanup)

describe('DataForge UI', () => {
  it('renders a queue state and accessible table data', () => {
    render(<Table columns={[{ key: 'status', label: 'Status', render: row => <Badge value={row.status}/> }]}
      rows={[{ id: 'first', status: 'pending' }]} />)
    expect(screen.getByRole('columnheader', { name: 'Status' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: 'Queued' })).toBeInTheDocument()
  })

  it('prevents pagination before the first page', async () => {
    const update = vi.fn()
    render(<Pagination total={33} page={1} limit={20} onChange={update} />)
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(update).toHaveBeenCalledWith(2)
  })

  it('validates registration email and password', async () => {
    render(<MemoryRouter><Auth mode="register" /></MemoryRouter>)
    await userEvent.type(screen.getByLabelText('Full name'), 'Demo User')
    await userEvent.type(screen.getByLabelText('Email address'), 'bad-email')
    await userEvent.type(screen.getByLabelText('Password'), 'short')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByText('Enter a valid email address')).toBeInTheDocument()
    expect(await screen.findByText('Use at least 12 characters')).toBeInTheDocument()
  })

  it('calls a destructive operation only after confirmation', async () => {
    HTMLDialogElement.prototype.showModal ??= function showModal() { this.open = true }
    const confirm = vi.fn()
    const close = vi.fn()
    render(<Confirm title="Delete dataset?" onConfirm={confirm} onClose={close} />)
    expect(confirm).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(confirm).toHaveBeenCalledOnce()
    expect(close).toHaveBeenCalledOnce()
  })
})
