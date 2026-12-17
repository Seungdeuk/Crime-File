import { render, screen, fireEvent } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { Button, Doc, Sheet, Tabs } from './index.tsx'

describe('ui primitives', () => {
  it('Button defaults to type=button and forwards clicks', () => {
    const f = vi.fn()
    render(<Button onClick={f}>확인</Button>)
    const b = screen.getByRole('button', { name: '확인' })
    expect(b).toHaveAttribute('type', 'button')
    fireEvent.click(b)
    expect(f).toHaveBeenCalledOnce()
  })
  it('Doc renders stamp attribute', () => {
    render(<Doc stamp="극비">본문</Doc>)
    expect(screen.getByText('본문').closest('article')).toHaveAttribute('data-stamp', '극비')
  })
  it('Tabs marks the selected tab', () => {
    render(<Tabs label="t" value="b" onChange={() => {}} tabs={[{ id: 'a', label: 'A' }, { id: 'b', label: 'B' }]} />)
    expect(screen.getByRole('tab', { name: 'B' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tab', { name: 'A' })).toHaveAttribute('aria-selected', 'false')
  })
  it('Sheet closes on Escape and is a labelled dialog', () => {
    const close = vi.fn()
    render(<Sheet open onClose={close} title="증거">내용</Sheet>)
    expect(screen.getByRole('dialog', { name: '증거' })).toBeInTheDocument()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(close).toHaveBeenCalled()
  })
})
