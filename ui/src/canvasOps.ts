import { convertToExcalidrawElements } from '@excalidraw/excalidraw'
import { parseMermaidToExcalidraw } from '@excalidraw/mermaid-to-excalidraw'
import type { CanvasElement, CanvasOperation } from './types'

const SIZE = { width: 200, height: 80 }
const GAP = 60

type Box = { x: number; y: number; width: number; height: number }
type Skeleton = Record<string, unknown>

const box = (e: CanvasElement) => e as unknown as Box
const convert = (skeletons: Skeleton[]) =>
  convertToExcalidrawElements(skeletons as never, { regenerateIds: false }) as unknown as CanvasElement[]
const newId = () => `agent-${crypto.randomUUID().slice(0, 8)}`
const touched = (e: CanvasElement, fields: Record<string, unknown>): CanvasElement => ({
  ...e,
  ...fields,
  version: e.version + 1,
  versionNonce: Math.floor(Math.random() * 2 ** 31),
  updated: Date.now(),
})

/** The point on the edge of a box on the line to a target point. */
function edge(from: Box, to: { x: number; y: number }) {
  const cx = from.x + from.width / 2
  const cy = from.y + from.height / 2
  const dx = to.x - cx
  const dy = to.y - cy
  const scale = 1 / Math.max(Math.abs(dx) / (from.width / 2 + 4), Math.abs(dy) / (from.height / 2 + 4), 1)
  return { x: cx + dx * scale, y: cy + dy * scale }
}

const centre = (b: Box) => ({ x: b.x + b.width / 2, y: b.y + b.height / 2 })

/** Where new things go when no place is given: below everything on the board. */
function below(all: CanvasElement[]) {
  const live = all.filter(e => !e.isDeleted).map(box)
  if (!live.length) return { x: 100, y: 100 }
  return { x: Math.min(...live.map(b => b.x)), y: Math.max(...live.map(b => b.y + b.height)) + GAP }
}

/** Applies the agent's operations with Excalidraw's own layout. All or nothing: an error
 *  leaves the scene as it was. */
export async function applyOperations(scene: CanvasElement[], operations: CanvasOperation[]) {
  // text is measured as it is laid out: with a font still loading, labels come out clipped
  const letters = operations.map(o => `${o.text ?? ''}${o.source ?? ''}`).join('') || 'a'
  await document.fonts.load('20px Excalifont', letters)
  const all = new Map(scene.map(e => [e.id, e]))
  const changed = new Set<string>()
  const created: string[] = []
  const refs = new Map<string, string>()
  const put = (element: CanvasElement) => {
    all.set(element.id, element)
    changed.add(element.id)
  }
  const find = (name: string) => {
    const found = all.get(refs.get(name) ?? name)
    if (!found || found.isDeleted) throw new Error(`no element "${name}"`)
    return found
  }
  const labelOf = (id: string) => [...all.values()].find(e => e.containerId === id && !e.isDeleted)

  const arrow = (operation: CanvasOperation, id: string) => {
    const from = operation.from ? find(operation.from) : undefined
    const to = operation.to ? find(operation.to) : undefined
    const free = { ...below([...all.values()]), ...(operation.x === undefined ? {} : { x: operation.x, y: operation.y! }) }
    const start = from ? edge(box(from), to ? centre(box(to)) : free) : free
    const end = to
      ? edge(box(to), from ? centre(box(from)) : start)
      : { x: start.x + (operation.width ?? 150), y: start.y + (operation.height ?? 0) }
    const targets = [from, to].filter((e): e is CanvasElement => !!e)
    const made = convert([
      // the targets go in too, so Excalidraw binds the arrow to them
      ...targets.map(e => ({ ...e })),
      {
        type: 'arrow',
        id,
        x: start.x,
        y: start.y,
        width: end.x - start.x,
        height: end.y - start.y,
        points: [[0, 0], [end.x - start.x, end.y - start.y]],
        ...(operation.text ? { label: { text: operation.text } } : {}),
        ...(operation.color ? { strokeColor: operation.color } : {}),
        ...(from ? { start: { id: from.id } } : {}),
        ...(to ? { end: { id: to.id } } : {}),
      },
    ])
    for (const element of made) {
      const target = targets.find(t => t.id === element.id)
      if (!target) put(element)
      else put(touched(target, { boundElements: element.boundElements }))
    }
  }

  for (const operation of operations) {
    if (operation.op === 'add') {
      const id = newId()
      if (operation.ref) refs.set(operation.ref, id)
      if (operation.type === 'arrow') arrow(operation, id)
      else {
        const place = operation.x === undefined || operation.y === undefined ? below([...all.values()]) : operation
        const shape: Skeleton =
          operation.type === 'text'
            ? { type: 'text', id, x: place.x, y: place.y, text: operation.text ?? '' }
            : {
                type: operation.type ?? 'rectangle',
                id,
                x: place.x,
                y: place.y,
                width: operation.width ?? SIZE.width,
                height: operation.height ?? SIZE.height,
                ...(operation.text ? { label: { text: operation.text } } : {}),
              }
        convert([{ ...shape, ...(operation.color ? { strokeColor: operation.color } : {}) }]).forEach(put)
      }
      created.push(id)
    } else if (operation.op === 'delete') {
      const element = find(operation.id!)
      put(touched(element, { isDeleted: true }))
      const label = labelOf(element.id)
      if (label) put(touched(label, { isDeleted: true }))
    } else if (operation.op === 'update') {
      const element = find(operation.id!)
      const now = box(element)
      const next = {
        x: operation.x ?? now.x,
        y: operation.y ?? now.y,
        width: operation.width ?? now.width,
        height: operation.height ?? now.height,
      }
      const color = operation.color ? { strokeColor: operation.color } : {}
      const label = labelOf(element.id)
      if (element.type === 'text') {
        const [text] = convert([{ ...element, ...next, ...color, text: operation.text ?? element.text }])
        const measured = operation.text === undefined ? {} : { text: operation.text, originalText: operation.text }
        put(touched(element, { ...next, ...color, ...measured, width: box(text!).width, height: box(text!).height }))
        continue
      }
      let moved = touched(element, { ...next, ...color })
      const words = operation.text ?? (label?.text as string | undefined)
      if (words !== undefined) {
        // a label is laid out anew inside the shape
        if (label) put(touched(label, { isDeleted: true }))
        const bound = ((element.boundElements as { id: string }[] | null) ?? []).filter(b => b.id !== label?.id)
        const [shape, fresh] = convert([{ ...moved, boundElements: bound, label: { text: words, id: newId() } }])
        moved = touched(element, { ...next, ...color, boundElements: [...bound, { type: 'text', id: fresh!.id }], height: box(shape!).height })
        put({ ...fresh!, containerId: element.id })
      }
      put(moved)
      // arrows tied to a shape that moved are drawn again between the same ends
      for (const tied of [...all.values()]) {
        const start = (tied.startBinding as { elementId: string } | null)?.elementId
        const end = (tied.endBinding as { elementId: string } | null)?.elementId
        if (tied.type !== 'arrow' || tied.isDeleted || ![start, end].includes(element.id)) continue
        if (!start || !end) continue
        const a = edge(box(find(start)), centre(box(find(end))))
        const b = edge(box(find(end)), centre(box(find(start))))
        put(touched(tied, { x: a.x, y: a.y, width: Math.abs(b.x - a.x), height: Math.abs(b.y - a.y), points: [[0, 0], [b.x - a.x, b.y - a.y]] }))
      }
    } else if (operation.op === 'mermaid') {
      const parsed = await parseMermaidToExcalidraw(operation.source ?? '')
      const made = convertToExcalidrawElements(parsed.elements, { regenerateIds: true }) as unknown as CanvasElement[]
      if (parsed.files) throw new Error('this kind of Mermaid diagram becomes a picture; use a flowchart')
      const place = operation.x === undefined || operation.y === undefined ? below([...all.values()]) : operation
      const left = Math.min(...made.map(e => box(e).x))
      const top = Math.min(...made.map(e => box(e).y))
      for (const element of made) {
        put({ ...element, x: box(element).x - left + place.x!, y: box(element).y - top + place.y! } as CanvasElement)
        if (!element.containerId) created.push(element.id)
      }
    }
  }
  return { elements: [...all.values()], changed: [...changed].map(id => all.get(id)!), created }
}
