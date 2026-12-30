import { createContext, useContext } from 'react'

export const Restored = createContext({ refs: new Set<string>(), change: (_ref: string, _done: boolean) => {} })

export function useRestoration() { return useContext(Restored) }
