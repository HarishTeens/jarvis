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

type Linked = { id: string }
type Binding = { elementId: string } | null | undefined

const BINDABLE = ['rectangle', 'ellipse', 'diamond', 'text']

/** The smallest box around the elements. A line's points can go left of or above its x, y. */
function around(elements: CanvasElement[]): Box {
  const corners = elements.flatMap(e => {
    const b = box(e)
    const points = e.points as [number, number][] | undefined
    return points
      ? points.map(([x, y]) => [b.x + x, b.y + y] as const)
      : [[b.x, b.y] as const, [b.x + b.width, b.y + b.height] as const]
  })
  const xs = corners.map(c => c[0])
  const ys = corners.map(c => c[1])
  const x = Math.min(...xs)
  const y = Math.min(...ys)
  return { x, y, width: Math.max(...xs) - x, height: Math.max(...ys) - y }
}

/** A copy of a drawing with new ids, as one group, scaled and moved to a place. */
function copied(source: CanvasElement[], place: { x: number; y: number }, scale: number) {
  const live = source.filter(e => !e.isDeleted)
  const ids = new Map(live.map(e => [e.id, newId()]))
  const groups = new Map<string, string>()
  const group = (old: string) => groups.get(old) ?? groups.set(old, newId()).get(old)!
  const whole = newId()
  const from = around(live)
  const bound = (b: unknown) => {
    const binding = b as Binding
    const id = binding && ids.get(binding.elementId)
    return id ? { ...binding, elementId: id } : null
  }
  return live.map(e => {
    const b = box(e)
    const groupIds = ((e.groupIds as string[] | undefined) ?? []).map(group)
    return {
      ...e,
      id: ids.get(e.id)!,
      x: place.x + (b.x - from.x) * scale,
      y: place.y + (b.y - from.y) * scale,
      width: b.width * scale,
      height: b.height * scale,
      ...(e.points ? { points: (e.points as number[][]).map(([x, y]) => [x! * scale, y! * scale]) } : {}),
      ...(e.fontSize ? { fontSize: (e.fontSize as number) * scale } : {}),
      // one outer group, so the operator and the agent move the copy as one
      groupIds: live.length > 1 ? [...groupIds, whole] : groupIds,
      containerId: ids.get(e.containerId as string) ?? null,
      boundElements: ((e.boundElements as Linked[] | null) ?? []).flatMap(l => {
        const id = ids.get(l.id)
        return id ? [{ ...l, id }] : []
      }),
      ...('startBinding' in e ? { startBinding: bound(e.startBinding), endBinding: bound(e.endBinding) } : {}),
      frameId: null,
      index: null, // Excalidraw gives the copy its own place in the order
      locked: false,
      version: 1,
      versionNonce: Math.floor(Math.random() * 2 ** 31),
      updated: Date.now(),
    } as unknown as CanvasElement
  })
}

/** The element of a drawing that stands for it: the largest, one an arrow can hold if any. */
function main(elements: CanvasElement[]) {
  const size = (e: CanvasElement) => box(e).width * box(e).height
  const holds = elements.filter(e => BINDABLE.includes(e.type as string) && !e.containerId)
  return [...(holds.length ? holds : elements)].sort((a, b) => size(b) - size(a))[0]!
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

  /** Draws an arrow again between two boxes; a free end stays where it is. */
  const redraw = (tied: CanvasElement, ends: { start?: Box; end?: Box }, bindings: Record<string, unknown> = {}) => {
    const points = tied.points as [number, number][]
    const last = points[points.length - 1]!
    const origin = { x: box(tied).x, y: box(tied).y }
    const tip = { x: origin.x + last[0], y: origin.y + last[1] }
    const a = ends.start ? edge(ends.start, ends.end ? centre(ends.end) : tip) : origin
    const b = ends.end ? edge(ends.end, ends.start ? centre(ends.start) : origin) : tip
    put(touched(tied, { ...bindings, x: a.x, y: a.y, width: Math.abs(b.x - a.x), height: Math.abs(b.y - a.y), points: [[0, 0], [b.x - a.x, b.y - a.y]] }))
  }

  /** Puts a copy of a drawing in the place of a shape, with its label and arrows. */
  const replace = (operation: CanvasOperation) => {
    const old = find(operation.id!)
    const gone = [...all.values()].filter(e => {
      const group = (old.groupIds as string[] | undefined)?.at(-1)
      return !e.isDeleted && (e.id === old.id || (group && (e.groupIds as string[]).includes(group)))
    })
    const goneIds = new Set(gone.map(e => e.id))
    const labels = [...all.values()].filter(e => !e.isDeleted && goneIds.has(e.containerId as string))
    const spot = around(gone)
    const source = operation.elements!
    const size = around(source)
    const scale = Math.min((operation.width ?? spot.width) / size.width, (operation.height ?? spot.height) / size.height)
    // centred where the old shape was
    const made = copied(
      source,
      { x: spot.x + (spot.width - size.width * scale) / 2, y: spot.y + (spot.height - size.height * scale) / 2 },
      scale,
    )
    const drawn = around(made)
    const stand = main(made)
    const words = operation.text ?? labels.map(l => l.text as string).join(' ')
    if (words) {
      const [text] = convert([{ type: 'text', id: newId(), x: 0, y: 0, text: words, fontSize: 16 }])
      const outer = (stand.groupIds as string[]).at(-1) ?? newId()
      made.forEach(e => {
        if (!(e.groupIds as string[]).includes(outer)) e.groupIds = [outer]
      })
      made.push({ ...text!, x: drawn.x + (drawn.width - box(text!).width) / 2, y: drawn.y + drawn.height + 8, groupIds: [outer] })
    }
    for (const element of [...gone, ...labels]) put(touched(element, { isDeleted: true }))
    const holds = BINDABLE.includes(stand.type as string)
    const held: { id: string; type: string }[] = []
    for (const tied of [...all.values()]) {
      if (tied.type !== 'arrow' || tied.isDeleted) continue
      const start = tied.startBinding as Binding
      const end = tied.endBinding as Binding
      const atStart = !!start && goneIds.has(start.elementId)
      const atEnd = !!end && goneIds.has(end.elementId)
      if (!atStart && !atEnd) continue
      const other = (binding: Binding) => {
        const found = binding && all.get(binding.elementId)
        return found && !found.isDeleted ? box(found) : undefined
      }
      redraw(
        tied,
        { start: atStart ? drawn : other(start), end: atEnd ? drawn : other(end) },
        {
          ...(atStart ? { startBinding: holds ? { ...start, elementId: stand.id } : null } : {}),
          ...(atEnd ? { endBinding: holds ? { ...end, elementId: stand.id } : null } : {}),
        },
      )
      if (holds) held.push({ id: tied.id, type: 'arrow' })
    }
    stand.boundElements = [...((stand.boundElements as Linked[] | null) ?? []), ...held]
    made.forEach(put)
    if (operation.ref) refs.set(operation.ref, stand.id)
    created.push(stand.id)
  }

  /** Moves a whole group by one distance, with its labels and the arrows tied to it. */
  const moveGroup = (members: CanvasElement[], dx: number, dy: number) => {
    const ids = new Set(members.map(e => e.id))
    const labels = [...all.values()].filter(e => !e.isDeleted && !ids.has(e.id) && ids.has(e.containerId as string))
    for (const element of [...members, ...labels]) {
      ids.add(element.id)
      put(touched(element, { x: box(element).x + dx, y: box(element).y + dy }))
    }
    for (const tied of [...all.values()]) {
      if (tied.type !== 'arrow' || tied.isDeleted || ids.has(tied.id)) continue
      const start = (tied.startBinding as Binding)?.elementId
      const end = (tied.endBinding as Binding)?.elementId
      if (!ids.has(start!) && !ids.has(end!)) continue
      const at = (id?: string) => (id && all.get(id) && !all.get(id)!.isDeleted ? box(all.get(id)!) : undefined)
      redraw(tied, { start: at(start), end: at(end) })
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
    } else if (operation.op === 'library') {
      const source = operation.elements!
      const size = around(source)
      const scale = operation.width ? operation.width / size.width : operation.height ? operation.height / size.height : 1
      const place = operation.x === undefined || operation.y === undefined ? below([...all.values()]) : { x: operation.x, y: operation.y }
      const made = copied(source, place, scale)
      made.forEach(put)
      const stand = main(made).id
      if (operation.ref) refs.set(operation.ref, stand)
      created.push(stand, ...made.filter(e => e.id !== stand && !e.containerId).map(e => e.id))
    } else if (operation.op === 'replace') {
      replace(operation)
    } else if (operation.op === 'delete') {
      const element = find(operation.id!)
      put(touched(element, { isDeleted: true }))
      const label = labelOf(element.id)
      if (label) put(touched(label, { isDeleted: true }))
    } else if (operation.op === 'update') {
      const element = find(operation.id!)
      const now = box(element)
      const group = (element.groupIds as string[] | undefined)?.at(-1)
      const onlyMoves = [operation.width, operation.height, operation.color, operation.text].every(v => v === undefined)
      if (group && onlyMoves) {
        const members = [...all.values()].filter(e => !e.isDeleted && (e.groupIds as string[] | undefined)?.includes(group))
        moveGroup(members, (operation.x ?? now.x) - now.x, (operation.y ?? now.y) - now.y)
        continue
      }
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
    } else {
      // never pass over an edit: the agent would report it as done
      throw new Error(`this page cannot do "${operation.op}"; reload it`)
    }
  }
  return { elements: [...all.values()], changed: [...changed].map(id => all.get(id)!), created }
}
