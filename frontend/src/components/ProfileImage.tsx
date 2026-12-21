import type { PlayerDTO } from '../api/types.ts'
import { useAuthImage } from './useAuthImage.ts'
import { Icon } from '../ui/index.tsx'
import './profile.css'

/** 이름은 옆에 항상 표시한다. 투표 라벨 안에도 들어가므로 별도 조작을 만들지 않는다. */
export function ProfileImage({ player, token }: { player: PlayerDTO; token: string }) {
  const url = player.portrait?.url
  const { objectUrl } = useAuthImage(url ?? '', token, !!url)
  return (
    <span className="cf-profile" aria-hidden="true">
      {url && objectUrl ? <img src={objectUrl} alt="" /> : <Icon name="user" size={32} />}
    </span>
  )
}
