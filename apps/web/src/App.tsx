import { useEffect, useState } from 'react'
import type { User } from '@supabase/supabase-js'
import { ChatView } from './components/ChatView'
import { supabase } from './lib/supabase'

export function App() {
  const [user, setUser] = useState<User | null>(null)

  useEffect(() => {
    if (!supabase) return

    supabase.auth.getSession().then(({ data }) => {
      setUser(data.session?.user ?? null)
    })

    const { data: listener } = supabase.auth.onAuthStateChange((_event, session) => {
      setUser(session?.user ?? null)
    })

    return () => {
      listener.subscription.unsubscribe()
    }
  }, [])

  return <ChatView user={user} />
}

export default App
