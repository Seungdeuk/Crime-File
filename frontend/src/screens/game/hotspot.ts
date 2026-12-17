import type { InvestigationDTO, RectDTO } from '../../api/types.ts'

/** 아직 쓸 수 있는 기회: 갈 수 있는 장소 수와, 다녀온 장소들에서 더 조사할 수 있는 횟수. */
export function hotspotLeft(inv: InvestigationDTO): { places: number; objects: number } {
  const places = Math.max(0, Math.min(inv.chargesLeft, inv.locations.filter((l) => !l.visited).length))
  const objects = inv.locations.reduce((sum, l) => {
    if (!l.detail) return sum
    return sum + Math.max(0, Math.min(l.detail.objectsLeft, l.detail.objects.filter((o) => !o.checked && !o.puzzleRef).length))
  }, 0)
  return { places, objects }
}

/** 비율 좌표를 CSS 백분율로. 그림과 같은 상자 안에서 쓰므로 확대해도 어긋나지 않는다. */
export function rectStyle(r: RectDTO) {
  const pct = (v: number) => `${Math.round(v * 100000) / 1000}%`
  return { left: pct(r.x), top: pct(r.y), width: pct(r.w), height: pct(r.h) }
}
