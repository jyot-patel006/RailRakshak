import { lazy, Suspense, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { Loading } from './components/ui'
import { AuthProvider, useAuth } from './lib/auth'
import { I18nProvider } from './lib/i18n'
import { LiveProvider } from './lib/live'
import Landing from './pages/Landing'
import Login from './pages/Login'

const Dashboard = lazy(() => import('./pages/Dashboard'))
const Trains = lazy(() => import('./pages/Trains'))
const Wagons = lazy(() => import('./pages/Wagons'))
const Seals = lazy(() => import('./pages/Seals'))
const LiveMap = lazy(() => import('./pages/LiveMap'))
const Alerts = lazy(() => import('./pages/Alerts'))
const Incidents = lazy(() => import('./pages/Incidents'))
const IncidentDetail = lazy(() => import('./pages/IncidentDetail'))
const Analytics = lazy(() => import('./pages/Analytics'))
const Reports = lazy(() => import('./pages/Reports'))
const Devices = lazy(() => import('./pages/Devices'))
const Simulator = lazy(() => import('./pages/Simulator'))
const UsersPage = lazy(() => import('./pages/Users'))
const Audit = lazy(() => import('./pages/Audit'))
const SettingsPage = lazy(() => import('./pages/Settings'))
const Officer = lazy(() => import('./pages/Officer'))

function Private({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth()
  if (!ready) return <Loading />
  if (!user) return <Navigate to="/login" replace />
  return <LiveProvider>{children}</LiveProvider>
}

export default function App() {
  return (
    <I18nProvider>
      <AuthProvider>
        <BrowserRouter>
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route path="/" element={<Landing />} />
              <Route path="/login" element={<Login />} />
              <Route path="/officer" element={<Private><Officer /></Private>} />
              <Route path="/app" element={<Private><Layout /></Private>}>
                <Route index element={<Dashboard />} />
                <Route path="trains" element={<Trains />} />
                <Route path="trains/:id" element={<Trains />} />
                <Route path="wagons" element={<Wagons />} />
                <Route path="seals" element={<Seals />} />
                <Route path="map" element={<LiveMap />} />
                <Route path="alerts" element={<Alerts />} />
                <Route path="incidents" element={<Incidents />} />
                <Route path="incidents/:id" element={<IncidentDetail />} />
                <Route path="analytics" element={<Analytics />} />
                <Route path="reports" element={<Reports />} />
                <Route path="devices" element={<Devices />} />
                <Route path="simulator" element={<Simulator />} />
                <Route path="users" element={<UsersPage />} />
                <Route path="audit" element={<Audit />} />
                <Route path="settings" element={<SettingsPage />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </I18nProvider>
  )
}
