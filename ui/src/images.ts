// Images to send with a message, made small enough on the way.

export type Image = { media_type: string; data: string } // data in base64

export const MOST = 5
const SIDE = 2000 // pixels: more is not read better
const AS_IT_IS = 1_500_000 // bytes
const LARGEST = 3_000_000
const KINDS = ['image/png', 'image/jpeg', 'image/gif', 'image/webp']

export const source = (image: Image) => `data:${image.media_type};base64,${image.data}`

const read = (blob: Blob) =>
  new Promise<Image>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve({ media_type: blob.type, data: String(reader.result).split(',')[1] })
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })

/** The file as an image to send. Throws when the browser cannot read it as one. */
export async function prepare(file: File): Promise<Image> {
  const bitmap = await createImageBitmap(file)
  try {
    const longest = Math.max(bitmap.width, bitmap.height)
    if (KINDS.includes(file.type) && file.size <= AS_IT_IS && longest <= SIDE) return await read(file)
    let scale = Math.min(1, SIDE / longest)
    for (;;) {
      const canvas = document.createElement('canvas')
      canvas.width = Math.max(1, Math.round(bitmap.width * scale))
      canvas.height = Math.max(1, Math.round(bitmap.height * scale))
      const paint = canvas.getContext('2d')!
      const encode = (type: string) =>
        new Promise<Blob>((resolve, reject) => canvas.toBlob(b => (b ? resolve(b) : reject(new Error('encode'))), type, 0.85))
      paint.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
      let blob = await encode('image/png') // keeps the text of a screenshot sharp
      if (blob.size > LARGEST) {
        paint.globalCompositeOperation = 'destination-over'
        paint.fillStyle = '#fff' // JPEG has no clear parts
        paint.fillRect(0, 0, canvas.width, canvas.height)
        blob = await encode('image/jpeg')
      }
      if (blob.size <= LARGEST) return await read(blob)
      scale *= 0.75
    }
  } finally {
    bitmap.close()
  }
}
