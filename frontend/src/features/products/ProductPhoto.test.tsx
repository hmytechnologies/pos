import { afterEach, expect, it, vi } from 'vitest'
import { prepareProductPhoto } from './ProductPhoto'

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

it.each([[1600, 1200, 800, 600], [400, 1200, 267, 800], [200, 100, 200, 100]])('resizes %sx%s without stretching or upscaling', async (width, height, expectedWidth, expectedHeight) => {
  vi.stubGlobal('Image', class {
    src = ''
    naturalWidth = width
    naturalHeight = height
    decode = vi.fn().mockResolvedValue(undefined)
  })
  vi.stubGlobal('URL', { createObjectURL: vi.fn().mockReturnValue('blob:source'), revokeObjectURL: vi.fn() })
  const drawImage = vi.fn()
  const context = { fillStyle: '', fillRect: vi.fn(), drawImage }
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => context as unknown as CanvasRenderingContext2D)
  const encode = vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(function (this: HTMLCanvasElement, callback) {
    expect(this.width).toBe(expectedWidth)
    expect(this.height).toBe(expectedHeight)
    callback(new Blob(['jpeg'], { type: 'image/jpeg' }))
  })
  const file = await prepareProductPhoto(new File(['png'], 'upload.png', { type: 'image/png' }))
  expect(file.type).toBe('image/jpeg')
  expect(drawImage).toHaveBeenCalledWith(expect.anything(), 0, 0, expectedWidth, expectedHeight)
  expect(encode).toHaveBeenCalledWith(expect.any(Function), 'image/jpeg', 0.85)
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:source')
})

it('releases the source and rejects undecodable photos', async () => {
  vi.stubGlobal('Image', class {
    src = ''
    decode = vi.fn().mockRejectedValue(new Error('Invalid image'))
  })
  vi.stubGlobal('URL', { createObjectURL: vi.fn().mockReturnValue('blob:source'), revokeObjectURL: vi.fn() })
  await expect(prepareProductPhoto(new File(['bad'], 'bad.jpg', { type: 'image/jpeg' }))).rejects.toThrow('Invalid image')
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:source')
})
