import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, getToken, setToken } from './api'

export type User = {
  id: number
  username: string
  full_name: string
  role: string
  role_label: string
  permissions: string[]
  division: string
  email?: string
}

type Ctx = {
  user: User | null
  ready: boolean
  login: (u: string, p: string) => Promise<User>
  logout: () => void
  can: (perm: string) => boolean
}

const AuthCtx = createContext<Ctx>(null as unknown as Ctx)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [ready, setReady] = useState(false)
  useEffect(() => {
    if (!getToken()) return setReady(true)
    api<User>('/api/auth/me')
      .then(setUser)
      .catch(() => setToken(null))
      .finally(() => setReady(true))
  }, [])
  const login = async (username: string, password: string) => {
    const r = await api<{ token: string; user: User }>('/api/auth/login', { body: { username, password } })
    setToken(r.token)
    setUser(r.user)
    return r.user
  }
  const logout = () => {
    setToken(null)
    setUser(null)
    location.href = '/login'
  }
  const can = (perm: string) => !!user && (user.permissions.includes('*') || user.permissions.includes(perm))
  return <AuthCtx.Provider value={{ user, ready, login, logout, can }}>{children}</AuthCtx.Provider>
}

export const useAuth = () => useContext(AuthCtx)
