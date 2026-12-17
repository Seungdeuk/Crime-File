import { describe, expect, it } from 'vitest'
import { makePhase, makeState } from '../test/gameState.ts'
import { boardAvailable, phaseLabel, screenKind } from './names.ts'

const kindOf = (type: string, stage: 'main' | 'revote' | 'revote_discussion' = 'main') =>
  screenKind(makeState({ phase: makePhase({ type, stage }) }))

describe('screenKind', () => {
  it.each([
    ['role_read', 'role_read'],
    ['briefing', 'briefing'],
    ['introduction', 'introduction'],
    ['investigation', 'investigation'],
    ['discussion', 'discussion'],
    ['midgame', 'midgame'],
    ['final_defense', 'final_defense'],
    ['vote', 'vote'],
    ['something_new', 'other'],
  ])('%s -> %s', (type, kind) => {
    expect(kindOf(type)).toBe(kind)
  })
  it('revote stages override the round type', () => {
    expect(kindOf('discussion', 'revote')).toBe('vote')
    expect(kindOf('vote', 'revote_discussion')).toBe('discussion')
  })
  it('no phase -> other', () => {
    expect(screenKind(makeState({ phase: null }))).toBe('other')
  })
  it('board is offered from investigation on', () => {
    expect(boardAvailable(makeState({ phase: makePhase({ type: 'briefing' }) }))).toBe(false)
    expect(boardAvailable(makeState({ phase: makePhase({ type: 'final_defense' }) }))).toBe(true)
  })
  it('phaseLabel names revote stages', () => {
    expect(phaseLabel(makeState({ phase: makePhase({ stage: 'revote' }) }))).toBe('재투표')
    expect(phaseLabel(makeState({ phase: makePhase({ type: 'final_defense' }) }))).toBe('최종 변론')
  })
})
