import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Button, ErrorNote, Field, Input, Loading, Modal, PageHeader, Panel, Select, Table, useFetch } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ago } from '../lib/format'

export default function Users() {
  const { can, user: me } = useAuth()
  const users = useFetch<any[]>('/api/users')
  const roles = useFetch<any[]>('/api/roles')
  const officers = useFetch<any[]>('/api/officers')
  const [open, setOpen] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const manage = can('users.manage')
  const patch = async (id: number, body: object) => {
    setErr(null)
    try { await api(`/api/users/${id}`, { method: 'PATCH', body }); users.reload(); officers.reload() } catch (e: any) { setErr(e.message) }
  }
  const duty = Object.fromEntries((officers.data ?? []).map((o) => [o.username, o]))
  return (
    <div className="space-y-5">
      <PageHeader title="Users" sub="Accounts, roles and duty status. Permissions follow the role; every change is written to the audit log."
        actions={manage ? <Button onClick={() => setOpen(true)}><Plus size={16} /> Add user</Button> : null} />
      <ErrorNote error={err} />
      <Panel pad={false}>
        {!users.data ? <Loading /> : (
          <Table head={['Name', 'Username', 'Role', 'Division', 'On duty', 'Last sign-in', 'Account']}>
            {users.data.map((u) => (
              <tr key={u.id}>
                <td className="font-semibold">{u.full_name}<div className="ink-3 text-xs">{u.email}</div></td>
                <td>{u.username}</td>
                <td>{manage && u.id !== me?.id ? (
                  <Select aria-label={`Role for ${u.username}`} className="!py-1" value={u.role} onChange={(e) => patch(u.id, { role: e.target.value })}>
                    {roles.data?.map((r) => <option key={r.name} value={r.name}>{r.label}</option>)}
                  </Select>) : u.role_label}</td>
                <td>{u.division}</td>
                <td>{duty[u.username] ? (
                  <label className="flex items-center gap-2"><input type="checkbox" disabled={!manage} checked={duty[u.username].on_duty} onChange={(e) => patch(u.id, { on_duty: e.target.checked })} /> {duty[u.username].badge_no}</label>
                ) : '—'}</td>
                <td className="ink-3">{ago(u.last_login)}</td>
                <td>{manage && u.id !== me?.id ? <Button size="sm" variant={u.active ? 'outline' : 'primary'} onClick={() => patch(u.id, { active: !u.active })}>{u.active ? 'Deactivate' : 'Reactivate'}</Button> : u.active ? 'Active' : 'Inactive'}</td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
      <Panel title="Roles and permissions" pad={false}>
        <Table head={['Role', 'Permissions']} dense>
          {roles.data?.map((r) => <tr key={r.name}><td className="font-semibold whitespace-nowrap">{r.label}</td><td className="ink-2">{r.permissions.includes('*') ? 'All permissions' : r.permissions.join(', ')}</td></tr>)}
        </Table>
      </Panel>
      <NewUser open={open} onClose={() => setOpen(false)} roles={roles.data ?? []} onDone={users.reload} />
    </div>
  )
}

function NewUser({ open, onClose, roles, onDone }: { open: boolean; onClose: () => void; roles: any[]; onDone: () => void }) {
  const [f, setF] = useState({ username: '', full_name: '', role: 'rpf', password: '', email: '', phone: '', division: '', badge_no: '' })
  const [err, setErr] = useState<string | null>(null)
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value })
  return (
    <Modal open={open} onClose={onClose} title="Add user">
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={async (e) => {
        e.preventDefault()
        try { await api('/api/users', { body: f }); onDone(); onClose() } catch (x: any) { setErr(x.message) }
      }}>
        <Field label="Full name"><Input required value={f.full_name} onChange={set('full_name')} /></Field>
        <Field label="Username"><Input required value={f.username} onChange={set('username')} /></Field>
        <Field label="Role"><Select value={f.role} onChange={set('role')}>{roles.map((r) => <option key={r.name} value={r.name}>{r.label}</option>)}</Select></Field>
        <Field label="Division"><Input value={f.division} onChange={set('division')} /></Field>
        <Field label="E-mail"><Input type="email" value={f.email} onChange={set('email')} /></Field>
        <Field label="Phone"><Input value={f.phone} onChange={set('phone')} /></Field>
        {f.role === 'rpf' || f.role === 'dso' ? <Field label="Badge number"><Input value={f.badge_no} onChange={set('badge_no')} /></Field> : null}
        <Field label="Initial password" hint="At least 10 characters, with upper and lower case and a digit"><Input required type="password" value={f.password} onChange={set('password')} /></Field>
        <div className="sm:col-span-2"><ErrorNote error={err} /></div>
        <div className="sm:col-span-2"><Button type="submit">Create user</Button></div>
      </form>
    </Modal>
  )
}
