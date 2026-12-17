import { useState } from 'react'
import { Button } from '../ui/index.tsx'

/** Two-step button: first tap asks for confirmation inline, second tap runs onConfirm. */
export function ConfirmButton({
  label,
  confirmText,
  confirmLabel = '확인',
  disabled = false,
  primary = false,
  danger = false,
  small = false,
  onConfirm,
}: {
  label: string
  confirmText: string
  confirmLabel?: string
  disabled?: boolean
  primary?: boolean
  danger?: boolean
  small?: boolean
  onConfirm: () => void
}) {
  const [asking, setAsking] = useState(false)
  if (!asking) {
    return (
      <Button tone={danger ? 'danger' : primary ? 'primary' : 'default'} small={small} disabled={disabled} onClick={() => setAsking(true)}>
        {label}
      </Button>
    )
  }
  return (
    <div className="cf-confirm" role="alertdialog" aria-label="확인">
      <p>{confirmText}</p>
      <div className="row">
        <Button
          tone="primary"
          disabled={disabled}
          onClick={() => {
            setAsking(false)
            onConfirm()
          }}
        >
          {confirmLabel}
        </Button>
        <Button onClick={() => setAsking(false)}>취소</Button>
      </div>
    </div>
  )
}
