import { useState, type ReactNode } from 'react'
import { Restored } from './useRestoration.ts'

export function RestorationProvider({ children }: {children: ReactNode}) {
  const [refs, setRefs] = useState(new Set<string>())
  function change(ref: string, done: boolean) {
    setRefs(old => {
      const next = new Set(old)
      if (done) next.add(ref)
      else next.delete(ref)
      return next
    })
  }
  return <Restored.Provider value={{refs, change}}>{children}</Restored.Provider>
}

