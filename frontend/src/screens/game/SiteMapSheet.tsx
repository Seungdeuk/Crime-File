import { useMemo } from 'react'
import type { ImageDTO } from '../../api/types.ts'
import ImageViewer from '../../components/ImageViewer.tsx'
import { Sheet } from '../../ui/index.tsx'

/** 현장 배치도를 언제든 여는 시트. 확대는 ImageViewer(탭하면 전체화면·확대). */
export function SiteMapSheet({ open, onClose, siteMap, token }: { open: boolean; onClose: () => void; siteMap: ImageDTO | null | undefined; token: string }) {
  const images = useMemo(
    () => (siteMap ? [{ url: siteMap.url, alt: siteMap.alt ?? '현장 배치도' }] : []),
    [siteMap],
  )
  return (
    <Sheet open={open} onClose={onClose} title="현장 배치도">
      {images.length === 0 ? (
        <p className="muted">이 사건에는 현장 배치도가 없습니다.</p>
      ) : (
        <>
          <p className="muted">그림을 누르면 크게 보고 확대할 수 있습니다.</p>
          <ImageViewer images={images} token={token} />
        </>
      )}
    </Sheet>
  )
}
