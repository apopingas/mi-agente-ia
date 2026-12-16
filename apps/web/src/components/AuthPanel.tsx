import { useState, type FormEvent } from 'react'
import { LogIn, LogOut, ShieldCheck, X } from 'lucide-react'
import type { User } from '@supabase/supabase-js'
import { isSupabaseConfigured, supabase } from '../lib/supabase'

interface AuthPanelProps {
  user: User | null
  onClose: () => void
}

export function AuthPanel({ user, onClose }: AuthPanelProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [status, setStatus] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function handleSignIn(e: FormEvent) {
    e.preventDefault()
    if (!supabase) return
    setLoading(true)
    setStatus(null)
    const { error } = await supabase.auth.signInWithPassword({ email, password })
    if (error) {
      setStatus(error.message)
    } else {
      setStatus('Sesión iniciada correctamente.')
      onClose()
    }
    setLoading(false)
  }

  async function handleSignUp() {
    if (!supabase) return
    setLoading(true)
    setStatus(null)
    const { error } = await supabase.auth.signUp({ email, password })
    setStatus(error ? error.message : 'Cuenta creada. Revisa tu correo para confirmar.')
    setLoading(false)
  }

  async function handleSignOut() {
    if (!supabase) return
    await supabase.auth.signOut()
    onClose()
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-sm rounded-2xl border border-border bg-surface p-5 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-blue-400" />
            <h2 className="text-base font-semibold text-zinc-100">Cuenta (Supabase Auth)</h2>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {!isSupabaseConfigured ? (
          <div className="space-y-2 text-sm text-zinc-400">
            <p>
              Supabase aún no está configurado (<code className="text-zinc-200">VITE_SUPABASE_URL</code> /{' '}
              <code className="text-zinc-200">VITE_SUPABASE_ANON_KEY</code>).
            </p>
            <p className="text-xs text-zinc-500">
              Estás usando el modo local sin autenticación. Configura las variables en Vercel para habilitar sincronización.
            </p>
          </div>
        ) : user ? (
          <div className="space-y-4">
            <p className="text-sm text-zinc-300">
              Conectado como <span className="font-medium text-white">{user.email}</span>
            </p>
            <button
              onClick={handleSignOut}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-red-600/20 px-4 py-2 text-sm font-medium text-red-300 hover:bg-red-600/30"
            >
              <LogOut className="h-4 w-4" />
              Cerrar sesión
            </button>
          </div>
        ) : (
          <form onSubmit={handleSignIn} className="space-y-3">
            <input
              type="email"
              required
              placeholder="tu@correo.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-xl border border-border bg-background px-3 py-2 text-sm text-zinc-100 outline-none focus:border-blue-500"
            />
            <input
              type="password"
              required
              placeholder="Contraseña"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-xl border border-border bg-background px-3 py-2 text-sm text-zinc-100 outline-none focus:border-blue-500"
            />
            {status && <p className="text-xs text-blue-400">{status}</p>}
            <div className="flex gap-2 pt-1">
              <button
                type="submit"
                disabled={loading}
                className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-blue-600 px-3 py-2 text-sm font-medium text-white hover:bg-blue-500 disabled:opacity-50"
              >
                <LogIn className="h-4 w-4" />
                Entrar
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={handleSignUp}
                className="rounded-xl border border-border px-3 py-2 text-sm text-zinc-300 hover:bg-zinc-800"
              >
                Registro
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
