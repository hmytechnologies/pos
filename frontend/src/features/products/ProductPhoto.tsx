import { useEffect, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { api, apiErrors } from '../../lib/api'
import { buttonClass } from '../../components/ui'
import { useToast } from '../../components/Toast'
import type { Product } from './api'
import './photo.css'

export function ProductImage({ name, image }: { name: string; image?: string | null }) {
  const [failedImage, setFailedImage] = useState<string>()
  return <span className="product-photo">
    {image && image !== failedImage
      ? <img src={image} alt={name} loading="lazy" onError={() => setFailedImage(image)} />
      : <span className="product-photo-placeholder" role="img" aria-label={`No photo for ${name}`}>{name.trim().split(/\s+/).slice(0, 2).map((word) => word[0]).join('').toUpperCase() || '—'}</span>}
  </span>
}

export async function prepareProductPhoto(file: File): Promise<File> {
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) throw new Error('Choose a JPEG, PNG or WebP photo.')
  if (file.size > 2 * 1024 * 1024) throw new Error('Photo must be 2 MB or smaller.')
  const source = URL.createObjectURL(file)
  try {
    const image = new Image()
    image.src = source
    await image.decode()
    const scale = Math.min(1, 800 / Math.max(image.naturalWidth, image.naturalHeight))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale))
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale))
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Could not prepare this photo. Try another image.')
    context.fillStyle = '#eff4f7'
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.85))
    if (!blob) throw new Error('Could not prepare this photo. Try another image.')
    return new File([blob], 'product.jpg', { type: 'image/jpeg' })
  } finally {
    URL.revokeObjectURL(source)
  }
}

export function ProductPhoto({ product, disabled }: { product: Product; disabled: boolean }) {
  const client = useQueryClient()
  const toast = useToast()
  const input = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState<string>()
  const [problem, setProblem] = useState('')
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])
  const photo = useMutation({
    mutationFn: async (file: File | null) => {
      setProblem('')
      if (!file) return (await api.delete<Product>(`/products/${product.id}/image`)).data
      let prepared: File
      try {
        prepared = await prepareProductPhoto(file)
      } catch (error) {
        throw new Error(error instanceof Error && /^(Choose|Photo must|Could not prepare)/.test(error.message)
          ? error.message : 'Could not read this photo. Choose a valid JPEG, PNG or WebP image.', { cause: error })
      }
      setPreview(URL.createObjectURL(prepared))
      const body = new FormData()
      body.append('image', prepared)
      return (await api.put<Product>(`/products/${product.id}/image`, body)).data
    },
    onSuccess: (saved) => {
      client.setQueryData(['products', product.id], saved)
      void client.invalidateQueries({ queryKey: ['products'] })
      void client.invalidateQueries({ queryKey: ['sell', 'catalog'] })
      toast('Product photo saved')
    },
    onError: (error) => {
      const errors = apiErrors(error)
      setProblem(isAxiosError(error) ? errors.fields.image ?? errors.message ?? 'Could not save the photo. Try again.' : error.message)
    },
    onSettled: () => setPreview(undefined),
  })
  return <fieldset className="product-photo-field" disabled={disabled || photo.isPending}>
    <legend>Product photo</legend>
    <div className="product-photo-editor">
      <ProductImage name={product.name} image={preview ?? product.image} />
      <div>
        <p id="photo-help">JPEG, PNG or WebP, up to 2 MB. Photos are resized to 800px and shown without cropping.</p>
        <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" aria-label="Product photo" aria-describedby={`photo-help${problem ? ' photo-error' : ''}`} aria-invalid={!!problem} className="sr-only" onChange={(event) => {
          const file = event.target.files?.[0]
          event.target.value = ''
          if (file) photo.mutate(file)
        }} />
        <div className="product-photo-actions">
          <button type="button" className={buttonClass} onClick={() => input.current?.click()}>{product.image ? 'Replace' : 'Upload photo'}</button>
          {product.image && <button type="button" className={buttonClass} onClick={() => photo.mutate(null)}>Remove</button>}
        </div>
        {photo.isPending && <p role="status">Preparing and saving photo...</p>}
        {problem && <p id="photo-error" role="alert" className="text-danger">{problem}</p>}
      </div>
    </div>
  </fieldset>
}
