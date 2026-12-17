import '@testing-library/jest-dom/vitest'
import { afterEach } from 'vitest'
import { cleanup } from '@testing-library/react'
import { clearImageCache } from '../components/imageCache.ts'

afterEach(() => {
  cleanup()
  clearImageCache() // 이미지 메모리 캐시가 테스트 사이에 남지 않게
})
