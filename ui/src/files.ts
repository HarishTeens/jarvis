// Files other than images to send with a message: the server saves them for the session.

export type Attached = { name: string; data: string; size: number } // data in base64

export const FILES = 10
export const FILE_BYTES = 10_000_000 // of all the files of one message

export const size = (bytes: number) =>
  bytes < 1000 ? `${bytes} B` : bytes < 1_000_000 ? `${Math.round(bytes / 1000)} KB` : `${+(bytes / 1_000_000).toFixed(1)} MB`

/** Throws when the file cannot be read, as a folder cannot. */
export async function encode(file: File): Promise<Attached> {
  const name = file.name || 'pasted file'
  if (file.size > FILE_BYTES) return { name, data: '', size: file.size } // too large to be worth reading
  const bytes = new Uint8Array(await file.arrayBuffer())
  let text = ''
  for (let at = 0; at < bytes.length; at += 0x8000) text += String.fromCharCode(...bytes.subarray(at, at + 0x8000))
  return { name, data: btoa(text), size: bytes.length }
}
