import {
  Activity, BarChart3, Bell, BellRing, Cpu, FileText, FlaskConical, Gauge, Languages, LogOut, Map, Menu, Moon,
  ScrollText, Settings, ShieldCheck, Siren, Smartphone, Sun, TrainFront, Users, Volume2, VolumeX, Container,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { useT } from '../lib/i18n'
import { useLive } from '../lib/live'
import { SEVERITY } from './ui'

const NAV = [
  { to: '/app', label: 'Dashboard', Icon: Gauge, end: true },
  { to: '/app/trains', label: 'Live trains', Icon: TrainFront },
  { to: '/app/wagons', label: 'Wagons', Icon: Container },
  { to: '/app/seals', label: 'Smart seals', Icon: ShieldCheck },
  { to: '/app/map', label: 'Security map', Icon: Map },
  { to: '/app/alerts', label: 'Alerts', Icon: Siren },
  { to: '/app/incidents', label: 'Incidents', Icon: Activity },
  { to: '/app/analytics', label: 'Analytics', Icon: BarChart3, perm: 'analytics' },
  { to: '/app/reports', label: 'Reports', Icon: FileText, perm: 'reports' },
  { to: '/app/devices', label: 'Device health', Icon: Cpu, perm: 'devices.view' },
  { to: '/app/simulator', label: 'IoT simulator', Icon: FlaskConical, perm: 'simulator' },
  { to: '/app/users', label: 'Users', Icon: Users, perm: 'users.view' },
  { to: '/app/audit', label: 'Audit log', Icon: ScrollText, perm: 'audit.view' },
  { to: '/app/settings', label: 'Settings', Icon: Settings },
]

export function useTheme() {
  const [dark, setDark] = useState(() => localStorage.getItem('rr_theme') !== 'light')
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    localStorage.setItem('rr_theme', dark ? 'dark' : 'light')
  }, [dark])
  return { dark, setDark }
}

export function Logo({ small }: { small?: boolean }) {
  return (
    <span className="flex items-center gap-2">
      <svg width={small ? 26 : 30} height={small ? 26 : 30} viewBox="0 0 32 32" aria-hidden>
        <path d="M16 3 27 7.5v7.5c0 7-4.6 11.8-11 14-6.4-2.2-11-7-11-14V7.5z" fill="#2563EB" />
        <rect x="10.5" y="11.5" width="11" height="9" rx="1.6" fill="#fff" />
        <circle cx="16" cy="16" r="2" fill="#14B8A6" />
      </svg>
      {small ? null : <span className="font-display text-[22px] font-bold tracking-wide">RailRakshak</span>}
    </span>
  )
}

export default function Layout() {
  const { user, logout, can } = useAuth()
  const { t, lang, setLang } = useT()
  const { dark, setDark } = useTheme()
  const { connected, toasts, dismiss, sound, setSound, unread, clearUnread } = useLive()
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('rr_nav') === '1')
  const [mobileOpen, setMobileOpen] = useState(false)
  const loc = useLocation()
  useEffect(() => setMobileOpen(false), [loc.pathname])
  useEffect(() => {
    if (loc.pathname.startsWith('/app/alerts')) clearUnread()
  }, [loc.pathname, clearUnread])
  const toggle = () => {
    localStorage.setItem('rr_nav', collapsed ? '0' : '1')
    setCollapsed(!collapsed)
  }
  const items = NAV.filter((n) => !n.perm || can(n.perm))
  const nav = (
    <nav className="flex flex-col gap-0.5 px-2" aria-label="Main">
      {items.map(({ to, label, Icon, end }) => (
        <NavLink key={to} to={to} end={end} title={collapsed ? t(label) : undefined}
          className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-[15px] font-medium transition-colors ${isActive ? 'bg-electric text-white' : 'text-slate-300 hover:bg-white/5 hover:text-white'}`}>
          <Icon size={18} aria-hidden className="shrink-0" />
          {collapsed ? <span className="sr-only">{t(label)}</span> : <span className="truncate">{t(label)}</span>}
          {to === '/app/alerts' && unread > 0 ? (
            <span className="ml-auto rounded-full bg-danger px-1.5 text-xs font-bold text-white">{unread}</span>
          ) : null}
        </NavLink>
      ))}
      <a href="/officer" className="mt-3 flex items-center gap-3 rounded-lg border border-white/10 px-3 py-2 text-[15px] text-slate-300 hover:text-white">
        <Smartphone size={18} aria-hidden className="shrink-0" />
        {collapsed ? <span className="sr-only">{t('Officer app')}</span> : t('Officer app')}
      </a>
    </nav>
  )
  return (
    <div className="flex h-full">
      <aside className={`hidden shrink-0 flex-col bg-navy pb-3 text-white md:flex ${collapsed ? 'w-[68px]' : 'w-[236px]'} border-r border-white/5 transition-[width]`}>
        <div className="flex h-14 items-center justify-between px-4">
          <Link to="/app" aria-label="RailRakshak home"><Logo small={collapsed} /></Link>
        </div>
        <div className="flex-1 overflow-y-auto">{nav}</div>
        <button onClick={toggle} className="mx-2 mt-2 flex items-center gap-3 rounded-lg px-3 py-2 text-sm text-slate-400 hover:text-white" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
          <Menu size={18} aria-hidden /> {collapsed ? null : 'Collapse'}
        </button>
      </aside>
      {mobileOpen ? (
        <div className="fixed inset-0 z-[1100] bg-black/60 md:hidden" onClick={() => setMobileOpen(false)}>
          <aside className="h-full w-[250px] overflow-y-auto bg-navy py-3 text-white" onClick={(e) => e.stopPropagation()}>
            <div className="mb-3 px-4"><Logo /></div>
            {nav}
          </aside>
        </div>
      ) : null}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="surface flex h-14 shrink-0 items-center gap-2 border-x-0 border-t-0 px-3 md:px-5">
          <button className="rounded p-1.5 md:hidden" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu size={20} /></button>
          <span className={`flex items-center gap-1.5 text-[13px] font-medium ${connected ? 'text-ok' : 'text-amber'}`} role="status">
            <span className={`h-2 w-2 rounded-full ${connected ? 'bg-ok' : 'bg-amber'}`} aria-hidden />
            {connected ? 'Live feed connected' : 'Reconnecting to live feed…'}
          </span>
          <div className="ml-auto flex items-center gap-1">
            <IconBtn label={sound ? 'Mute audible alarms' : 'Enable audible alarms'} onClick={() => setSound(!sound)}>
              {sound ? <Volume2 size={18} /> : <VolumeX size={18} />}
            </IconBtn>
            {'Notification' in window && Notification.permission === 'default' ? (
              <IconBtn label="Enable desktop notifications" onClick={() => Notification.requestPermission()}><BellRing size={18} /></IconBtn>
            ) : null}
            <IconBtn label={lang === 'en' ? 'हिंदी में देखें' : 'View in English'} onClick={() => setLang(lang === 'en' ? 'hi' : 'en')}>
              <Languages size={18} /><span className="text-xs font-semibold">{lang === 'en' ? 'हि' : 'EN'}</span>
            </IconBtn>
            <IconBtn label={dark ? 'Switch to light mode' : 'Switch to dark mode'} onClick={() => setDark(!dark)}>
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </IconBtn>
            <Link to="/app/alerts" className="relative rounded-lg p-2 hover:bg-[var(--surface-2)]" aria-label={`Alerts, ${unread} new`}>
              <Bell size={18} />
              {unread ? <span className="absolute top-1 right-1 h-2 w-2 rounded-full bg-danger" /> : null}
            </Link>
            <div className="ml-2 hidden text-right leading-tight sm:block">
              <div className="text-sm font-semibold">{user?.full_name}</div>
              <div className="ink-3 text-xs">{user?.role_label} · {user?.division}</div>
            </div>
            <IconBtn label={t('Sign out')} onClick={logout}><LogOut size={18} /></IconBtn>
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto p-4 md:p-6"><Outlet /></main>
      </div>
      <div className="fixed right-4 bottom-4 z-[1200] flex w-[360px] max-w-[calc(100vw-2rem)] flex-col gap-2" aria-live="assertive">
        {toasts.map((ts) => (
          <div key={ts.id} className="rr-arrive surface flex gap-3 rounded-xl p-3 shadow-xl" style={{ borderLeft: `5px solid ${SEVERITY[ts.severity] ?? '#64748B'}` }}>
            <Siren size={20} style={{ color: SEVERITY[ts.severity] }} className="mt-0.5 shrink-0" aria-hidden />
            <Link to={ts.href ?? '/app/alerts'} onClick={() => dismiss(ts.id)} className="min-w-0 flex-1">
              <div className="text-sm font-semibold">{ts.title}</div>
              <div className="ink-3 truncate text-xs">{ts.body}</div>
            </Link>
            <button onClick={() => dismiss(ts.id)} className="ink-3 self-start text-xs hover:underline">Dismiss</button>
          </div>
        ))}
      </div>
    </div>
  )
}

function IconBtn({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} title={label} aria-label={label} className="ink-2 flex items-center gap-1 rounded-lg p-2 hover:bg-[var(--surface-2)]">
      {children}
    </button>
  )
}
