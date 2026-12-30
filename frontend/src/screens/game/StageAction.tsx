import { createContext, useContext, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useNavHeight } from './useNavHeight.ts'

const Slot = createContext<HTMLElement | null | false>(null)

// 탭 전환 애니메이션(transform)이 fixed의 기준을 바꾸지 않도록 패널 밖에 둔다.
export function StageFooter({ visible, children, shortcut }: { visible: boolean; shortcut?: ReactNode; children: ReactNode }) {
  const [slot, setSlot] = useState<HTMLDivElement | null>(null)
  useNavHeight(slot, '--cf-action-h')
  return (
    <Slot.Provider value={shortcut ? false : slot}>
      {children}
      <div ref={setSlot} className="gm-action-dock" hidden={!visible}>
        {shortcut && <div className="gm-action">{shortcut}</div>}
      </div>
    </Slot.Provider>
  )
}

export function StageAction({ status, children }: { status?: ReactNode; children: ReactNode }) {
  const slot = useContext(Slot)
  if (slot === false) return null
  const action = (
    <div className="gm-action" role="group" aria-label="단계 진행">
      {status && <span role="status">{status}</span>}
      {children}
    </div>
  )
  return slot ? createPortal(action, slot) : action
}
