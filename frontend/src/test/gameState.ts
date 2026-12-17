import type { PhaseDTO, PlayerDTO, StateDTO } from '../api/types.ts'

export function makePlayer(n: number, over: Partial<PlayerDTO> = {}): PlayerDTO {
  return {
    playerId: `p${n}`,
    seatNo: n,
    nickname: `참가자${n}`,
    isHost: n === 1,
    ready: true,
    connected: true,
    characterId: `c${n}`,
    publicName: `인물${n}`,
    ...over,
  }
}

export function makePhase(over: Partial<PhaseDTO> = {}): PhaseDTO {
  return {
    roundIndex: 0,
    roundId: 'r0',
    type: 'role_read',
    title: '역할 확인',
    mcText: '각자 역할 카드를 확인하세요.',
    durationSec: 120,
    endsAt: Date.now() + 120_000,
    stage: 'main',
    advanceMode: 'timer',
    paused: false,
    pausedRemainingMs: null,
    ...over,
  }
}

export function makeState(over: Partial<StateDTO> = {}): StateDTO {
  const players = [makePlayer(1), makePlayer(2), makePlayer(3), makePlayer(4)]
  return {
    version: 1,
    serverTime: Date.now(),
    room: { code: 'ABCD', status: 'RUNNING', scenarioId: 'syn-location', scenarioTitle: '합성 사건', targetPlayers: 4 },
    you: { playerId: 'p2', seatNo: 2, nickname: '참가자2', isHost: false, ready: true, characterId: 'c2' },
    players,
    phase: makePhase(),
    ...over,
  }
}
