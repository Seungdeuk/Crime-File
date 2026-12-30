import { createContext } from 'react'
import type { EvidenceCardDTO } from '../api/types.ts'

// Only the current user's acquired and shared DTOs. Never the catalog or solution.
export const VisibleCards = createContext<EvidenceCardDTO[]>([])
