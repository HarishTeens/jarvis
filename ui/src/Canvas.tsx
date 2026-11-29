import {
  CaptureUpdateAction,
  Excalidraw,
  exportToBlob,
  restoreElements,
} from '@excalidraw/excalidraw'
import '@excalidraw/excalidraw/index.css'
import type { ExcalidrawImperativeAPI } from '@excalidraw/excalidraw/types'
import { type MutableRefObject, useCallback, useEffect, useRef, useState } from 'react'
import { applyOperations } from './canvasOps'
import type { CanvasElement, CanvasEvent } from './types'
import type { Send } from './useServer'

const SEND_MS = 300

type Props = { events: MutableRefObject<((event: CanvasEvent) => void) | null>; send: Send; online: boolean }

const CELL = 180
const COLUMNS = 6

const base64 = (blob: Blob) =>
  new Promise<string>(resolve => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1]!)
    reader.readAsDataURL(blob)
  })

/** The icons in a numbered grid, so the agent can tell unnamed ones apart. */
async function sheet(icons: { number: number; elements: CanvasElement[] }[]) {
  const grid = document.createElement('canvas')
  grid.width = COLUMNS * CELL
  grid.height = Math.ceil(icons.length / COLUMNS) * CELL
  const pen = grid.getContext('2d')!
  pen.fillStyle = '#fff'
  pen.fillRect(0, 0, grid.width, grid.height)
  for (const [i, icon] of icons.entries()) {
    const picture = await createImageBitmap(
      await exportToBlob({
        elements: restoreElements(icon.elements as never, null).filter(e => !e.isDeleted) as never,
        appState: { exportBackground: true, viewBackgroundColor: '#ffffff' },
        files: null,
        maxWidthOrHeight: CELL - 40,
        mimeType: 'image/png',
      }),
    )
    const x = (i % COLUMNS) * CELL
    const y = Math.floor(i / COLUMNS) * CELL
    pen.drawImage(picture, x + (CELL - picture.width) / 2, y + 30 + (CELL - 40 - picture.height) / 2)
    pen.strokeStyle = '#ccc'
    pen.strokeRect(x, y, CELL, CELL)
    pen.fillStyle = '#000'
    pen.font = 'bold 18px sans-serif'
    pen.fillText(String(icon.number), x + 8, y + 22)
  }
  return new Promise<Blob>(resolve => grid.toBlob(blob => resolve(blob!), 'image/png'))
}

const stamp = (element: CanvasElement) => `${element.version}:${element.versionNonce}`

export default function Canvas({ events, send, online }: Props) {
  const [api, setApi] = useState<ExcalidrawImperativeAPI | null>(null)
  const [boards, setBoards] = useState<{ current: string; all: string[] }>({ current: '', all: [] })
  const board = useRef('')
  const known = useRef(new Map<string, string>()) // id: the version the server has
  const selected = useRef('')
  // until the saved library arrived, this page's library must not overwrite it
  const libraryLoaded = useRef(false)
  const timer = useRef<number | undefined>(undefined)
  const queue = useRef(Promise.resolve())

  const scene = useCallback(
    () => api!.getSceneElementsIncludingDeleted() as unknown as CanvasElement[],
    [api],
  )

  /** Sends what the operator changed since the last time. */
  const flush = useCallback(() => {
    window.clearTimeout(timer.current)
    timer.current = undefined
    if (!api || !board.current) return
    const changed = scene().filter(e => known.current.get(e.id) !== stamp(e))
    const picked = Object.keys(api.getAppState().selectedElementIds)
    if (!changed.length && picked.join() === selected.current) return
    changed.forEach(e => known.current.set(e.id, stamp(e)))
    selected.current = picked.join()
    send({ type: 'canvas_change', board: board.current, elements: changed, selected: picked })
  }, [api, scene, send])

  /** Merges elements from the server over the scene, newer versions first. */
  const merge = useCallback(
    (incoming: CanvasElement[]) => {
      const byId = new Map(scene().map(e => [e.id, e]))
      for (const element of incoming) {
        const mine = byId.get(element.id)
        if (!mine || element.version >= mine.version) byId.set(element.id, element)
        known.current.set(element.id, stamp(element))
      }
      api!.updateScene({ elements: [...byId.values()] as never, captureUpdate: CaptureUpdateAction.NEVER })
    },
    [api, scene],
  )

  const handle = useCallback(
    async (event: CanvasEvent) => {
      if (!api) return
      if (event.type === 'canvas_library') {
        // merged, so that icons this page already holds are saved too
        const items = await api.updateLibrary({ libraryItems: event.items as never, merge: true })
        libraryLoaded.current = true
        send({ type: 'canvas_library', items })
      } else if (event.type === 'canvas_scene') {
        board.current = event.board
        known.current = new Map(event.elements.map(e => [e.id, stamp(e)]))
        selected.current = ''
        api.updateScene({ elements: event.elements as never, captureUpdate: CaptureUpdateAction.NEVER })
        api.history.clear()
        setBoards({ current: event.board, all: event.boards })
        if (event.elements.some(e => !e.isDeleted)) api.scrollToContent(undefined, { fitToContent: true })
      } else if (event.board !== board.current) {
        if ('request_id' in event)
          send({ type: 'canvas_result', request_id: event.request_id, error: 'another board is on screen' })
      } else if (event.type === 'canvas_elements') {
        merge(event.elements)
      } else if (event.type === 'canvas_op') {
        try {
          flush() // the operator's edits go first, as theirs
          const { elements, changed, created } = await applyOperations(scene(), event.operations)
          changed.forEach(e => known.current.set(e.id, stamp(e)))
          // one capture: one undo reverts the whole edit of the agent
          api.updateScene({ elements: elements as never, captureUpdate: CaptureUpdateAction.IMMEDIATELY })
          api.scrollToContent(undefined, { fitToContent: true, animate: true })
          send({ type: 'canvas_result', request_id: event.request_id, elements: changed, created })
        } catch (error) {
          send({ type: 'canvas_result', request_id: event.request_id, error: String(error).slice(0, 300) })
        }
      } else if (event.type === 'canvas_library_picture') {
        try {
          send({ type: 'canvas_result', request_id: event.request_id, image: await base64(await sheet(event.icons)) })
        } catch (error) {
          send({ type: 'canvas_result', request_id: event.request_id, error: String(error).slice(0, 300) })
        }
      } else if (event.type === 'canvas_picture') {
        try {
          const blob = await exportToBlob({
            elements: api.getSceneElements(),
            appState: { ...api.getAppState(), exportBackground: true },
            files: api.getFiles(),
            maxWidthOrHeight: 1400,
            mimeType: 'image/png',
          })
          const url = await new Promise<string>(resolve => {
            const reader = new FileReader()
            reader.onload = () => resolve(String(reader.result))
            reader.readAsDataURL(blob)
          })
          send({ type: 'canvas_result', request_id: event.request_id, image: url.split(',')[1] })
        } catch (error) {
          send({ type: 'canvas_result', request_id: event.request_id, error: String(error).slice(0, 300) })
        }
      }
    },
    [api, flush, merge, scene, send],
  )

  useEffect(() => {
    if (!api || !online) return
    events.current = event => {
      queue.current = queue.current.then(() => handle(event)).catch(console.error)
    }
    send({ type: 'canvas_ready' })
    return () => {
      events.current = null
      libraryLoaded.current = false
      send({ type: 'canvas_gone' })
    }
  }, [api, online, events, handle, send])

  return (
    <>
      <div className="boards">
        <label>
          Board{' '}
          <select
            value={boards.current}
            onChange={e => {
              flush()
              send({ type: 'canvas_open', board: e.target.value })
            }}
          >
            {boards.all.map(name => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <button
          onClick={() => {
            const name = prompt('Name of the new board')?.trim()
            if (!name) return
            flush()
            send({ type: 'canvas_open', board: name })
          }}
        >
          New board
        </button>
        <small>You and the agent both draw here. Export is in the menu.</small>
      </div>
      <div className="board">
        <Excalidraw
          excalidrawAPI={setApi}
          theme="dark"
          onChange={() => {
            timer.current ??= window.setTimeout(flush, SEND_MS)
          }}
          onLibraryChange={items => {
            if (libraryLoaded.current) send({ type: 'canvas_library', items })
          }}
          UIOptions={{ tools: { image: false } }}
        />
      </div>
    </>
  )
}
