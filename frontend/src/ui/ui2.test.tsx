import { act, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { Button, Chip, ConnectionPill, EmptyState, Fieldset, Input, RadioCard, Sheet, Spinner, Textarea, ToastProvider } from './index.tsx'
import { useToast } from './toast.ts'

describe('forms', () => {
  it('Input links label, hint and error', () => {
    render(<Input label="닉네임" hint="12자 이내" error="필수입니다" />)
    const el = screen.getByLabelText('닉네임')
    expect(el).toHaveAttribute('aria-invalid', 'true')
    expect(el.getAttribute('aria-describedby')).toContain(screen.getByText('12자 이내').id)
    expect(screen.getByRole('alert')).toHaveTextContent('필수입니다')
  })
  it('Input without error has no aria-invalid; Textarea works', () => {
    render(<><Input label="a" /><Textarea label="메모" defaultValue="x" /></>)
    expect(screen.getByLabelText('a')).not.toHaveAttribute('aria-invalid')
    expect(screen.getByLabelText('메모').tagName).toBe('TEXTAREA')
  })
  it('Chip and RadioCard are radios inside a fieldset', () => {
    const f = vi.fn()
    render(
      <Fieldset legend="인원">
        <Chip name="n" checked={false} onChange={f}>4명</Chip>
        <RadioCard name="e" checked onChange={() => {}} title="EP.00">설명</RadioCard>
      </Fieldset>,
    )
    expect(screen.getByRole('group', { name: '인원' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: /4명/ }))
    expect(f).toHaveBeenCalled()
    expect(screen.getByRole('radio', { name: /EP\.00/ })).toBeChecked()
  })
})

describe('feedback', () => {
  it('Spinner, EmptyState, ConnectionPill render text', () => {
    render(<><Spinner label="로딩" /><EmptyState title="비었음" action={<Button>다시</Button>}>설명</EmptyState><ConnectionPill status="polling" /></>)
    expect(screen.getByText('로딩')).toBeInTheDocument()
    expect(screen.getByText('비었음')).toBeInTheDocument()
    expect(screen.getByText('주기적 갱신 중')).toBeInTheDocument()
  })
  it('Toast shows, can be dismissed, and auto-hides', () => {
    vi.useFakeTimers()
    function Tester() {
      const t = useToast()
      return <button onClick={() => t.show('저장됨', 'ok', 1000)}>go</button>
    }
    render(<ToastProvider><Tester /></ToastProvider>)
    fireEvent.click(screen.getByText('go'))
    expect(screen.getByText('저장됨')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('알림 닫기'))
    expect(screen.queryByText('저장됨')).toBeNull()
    fireEvent.click(screen.getByText('go'))
    act(() => { vi.advanceTimersByTime(1100) })
    expect(screen.queryByText('저장됨')).toBeNull()
    vi.useRealTimers()
  })
})

describe('Sheet focus', () => {
  it('traps Tab, keeps focus when parent re-renders, restores focus on close', () => {
    function Host() {
      const [open, setOpen] = useState(false)
      return (
        <>
          <button onClick={() => setOpen(true)}>열기</button>
          <Sheet open={open} onClose={() => setOpen(false)} title="시트"><button>하나</button></Sheet>
        </>
      )
    }
    render(<Host />)
    const opener = screen.getByText('열기')
    opener.focus()
    fireEvent.click(opener)
    const one = screen.getByText('하나')
    const close = screen.getByLabelText('닫기')
    one.focus()
    fireEvent.keyDown(document, { key: 'Tab' })
    expect(close).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true })
    expect(one).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(opener).toHaveFocus()
  })
})
