import { useId, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from 'react'
import './forms.css'

/** 입력 래퍼. 라벨·도움말·오류를 aria 로 연결한다. render 는 입력 요소에 펼칠 props 를 받는다. */
export interface FieldProps {
  label: string
  hint?: string
  error?: string | null
  className?: string
  children: (a: { id: string; 'aria-describedby'?: string; 'aria-invalid'?: true }) => ReactNode
}
export function Field({ label, hint, error, className = '', children }: FieldProps) {
  const id = useId()
  const hintId = `${id}-hint`
  const errId = `${id}-err`
  const describedBy = [hint && hintId, error && errId].filter(Boolean).join(' ') || undefined
  return (
    <div className={`cf-field ${className}`.trim()}>
      <label className="cf-field__label" htmlFor={id}>{label}</label>
      {children({ id, 'aria-describedby': describedBy, 'aria-invalid': error ? true : undefined })}
      {hint && <p id={hintId} className="cf-field__hint">{hint}</p>}
      {error && <p id={errId} className="cf-field__error" role="alert">{error}</p>}
    </div>
  )
}

type Common = { label: string; hint?: string; error?: string | null }
export function Input({ label, hint, error, className = '', ...rest }: Common & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(a) => <input className={`cf-input ${className}`.trim()} {...a} {...rest} />}
    </Field>
  )
}
export function Textarea({ label, hint, error, className = '', ...rest }: Common & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(a) => <textarea className={`cf-input cf-textarea ${className}`.trim()} {...a} {...rest} />}
    </Field>
  )
}

/** 라디오 묶음 (legend 제공). */
export function Fieldset({ legend, children, className = '' }: { legend: string; children: ReactNode; className?: string }) {
  return (
    <fieldset className={`cf-fieldset ${className}`.trim()}>
      <legend>{legend}</legend>
      {children}
    </fieldset>
  )
}

interface ChoiceProps {
  name: string
  value?: string
  checked: boolean
  onChange: () => void
  disabled?: boolean
}
/** 알약형 라디오 (인원 선택 등). 선택 상태는 체크 표시와 테두리로 함께 전달한다. */
export function Chip({ name, value, checked, onChange, disabled, children }: ChoiceProps & { children: ReactNode }) {
  return (
    <label className={`cf-chip ${checked ? 'is-selected' : ''}`.trim()}>
      <input type="radio" name={name} value={value} checked={checked} onChange={onChange} disabled={disabled} />
      <span aria-hidden="true" className="cf-chip__tick">{checked ? '✓' : ''}</span>
      {children}
    </label>
  )
}

/** 카드형 라디오 (에피소드 선택 등). */
export function RadioCard({ name, value, checked, onChange, disabled, title, children }: ChoiceProps & { title: string; children?: ReactNode }) {
  return (
    <label className={`cf-radiocard ${checked ? 'is-selected' : ''}`.trim()}>
      <input type="radio" name={name} value={value} checked={checked} onChange={onChange} disabled={disabled} />
      <span aria-hidden="true" className="cf-radiocard__tick">{checked ? '✓' : ''}</span>
      <span className="cf-radiocard__body">
        <strong className="cf-radiocard__title">{title}</strong>
        {children}
      </span>
    </label>
  )
}
