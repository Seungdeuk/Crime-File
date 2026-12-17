import { createContext, useContext } from 'react'

export type ToastTone = 'default' | 'ok' | 'error'
export interface ToastApi { show: (text: string, tone?: ToastTone, ms?: number) => void }
export const ToastCtx = createContext<ToastApi>({ show: () => {} })
export function useToast(): ToastApi { return useContext(ToastCtx) }
