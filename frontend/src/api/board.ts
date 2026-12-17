import { get, post } from './client.ts'

/** Mirrors backend/app/views/game_dto.py::BoardDTO (personal, own-eyes-only data). */
export interface BoardDTO {
  note: string
  noteRev: number
  suspectId?: string | null
  starred: string[]
  /** 증거별 메모 (Phase 7 계약 §1.3). 이전 서버는 키를 보내지 않을 수 있다. */
  memos?: { ref: string; text: string }[]
}

const base = (code: string) => `/rooms/${encodeURIComponent(code)}/me`

export function getBoard(code: string, token: string): Promise<BoardDTO> {
  return get<BoardDTO>(`${base(code)}/board`, token)
}

export function saveNote(code: string, token: string, text: string, baseRev: number, keepalive = false): Promise<BoardDTO> {
  return post<BoardDTO>(`${base(code)}/notes`, { text, baseRev }, token, { keepalive })
}

export function setStar(code: string, token: string, ref: string, starred: boolean): Promise<BoardDTO> {
  return post<BoardDTO>(`${base(code)}/star`, { ref, starred }, token)
}

export function setSuspect(code: string, token: string, suspectId: string | null): Promise<BoardDTO> {
  return post<BoardDTO>(`${base(code)}/suspect`, { suspectId }, token)
}

/** 빈 문자열이면 서버가 지운다. */
export function saveEvidenceMemo(code: string, token: string, ref: string, text: string, keepalive = false): Promise<BoardDTO> {
  return post<BoardDTO>(`${base(code)}/evidence-memo`, { ref, text }, token, { keepalive })
}

export interface ShareEvidenceRequest {
  evidenceRef: string
}

export function shareEvidence(code: string, token: string, req: ShareEvidenceRequest): Promise<unknown> {
  return post<unknown>(`/rooms/${encodeURIComponent(code)}/evidence/share`, { ...req }, token)
}
