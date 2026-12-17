import { createContext } from 'react'
import type { BoardHook } from '../hooks/useBoard.ts'

export const BoardCtx = createContext<{ board: BoardHook; want: () => void; writable: boolean } | null>(null)
