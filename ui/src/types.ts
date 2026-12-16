export type Block =
  | { type: 'text'; text: string }
  | { type: 'image'; media_type: string; data: string }
  | { type: 'tool'; id: string; name: string; input: unknown; result?: string; error?: boolean }

// what runs in the background of a session's worker; since is in seconds
export type Task = { id: string; kind: 'shell' | 'monitor' | 'agent' | 'task'; description: string; command: string; since: number }
export type Delivery = 'queued' | 'read' | 'dropped' // of a message sent during a turn
export type Message = { id: string; role: 'user' | 'assistant'; blocks: Block[]; at: number | null; delivery?: Delivery }

export type Question = {
  question: string
  header?: string
  multiSelect?: boolean
  options: { label: string; description?: string }[]
}

export type Ask = { request_id: string; tool: string; input: Record<string, unknown> }

export type Summary = {
  id: string
  cwd: string
  title: string
  model: string // the operator's choice; empty: no choice
  state: 'idle' | 'working' | 'needs_you' | 'failed'
  readonly: boolean
  live: boolean
  error: string
  tasks?: Task[]
  takes_images?: boolean // the server sends attached images on
  takes_files?: boolean // and saves other files for the session
  can_discard?: boolean // a queued message can be taken back
  foreground?: string[] // tool uses that run now and can be moved to the background
}

export type Tab = Summary & { messages: Message[]; asks: Ask[]; draft: string; unread?: boolean }

export type Row = { id: string; title: string; cwd: string; branch: string; last: number }

export type AgentLine = { id: string; who: 'operator' | 'agent' | 'status' | 'error'; text: string; at?: number }

/** 'off' until the server's pipeline is ready to hear. */
export type Activity = 'off' | 'listening' | 'hearing' | 'speaking'

export type CanvasElement = { id: string; version: number; versionNonce: number; [key: string]: unknown }

export type CanvasOperation = {
  op: 'add' | 'update' | 'delete' | 'mermaid' | 'library' | 'replace'
  elements?: CanvasElement[] // library and replace: the drawing to copy, from the server
  type?: 'rectangle' | 'ellipse' | 'diamond' | 'text' | 'arrow'
  ref?: string
  id?: string
  text?: string
  x?: number
  y?: number
  width?: number
  height?: number
  from?: string
  to?: string
  color?: string
  source?: string
}

export type CanvasEvent =
  | { type: 'canvas_scene'; board: string; boards: string[]; elements: CanvasElement[] }
  | { type: 'canvas_elements'; board: string; elements: CanvasElement[] }
  | { type: 'canvas_op'; request_id: string; board: string; operations: CanvasOperation[] }
  | { type: 'canvas_picture'; request_id: string; board: string }
  | { type: 'canvas_library'; items: unknown[] }
  | { type: 'canvas_library_picture'; request_id: string; board: string; icons: { number: number; elements: CanvasElement[] }[] }

export type ScratchVersion = { kind: 'markdown' | 'mermaid' | 'html' | 'svg' | 'table'; content: string; title: string; at: number }

export type ScratchItem = { id: string; versions: ScratchVersion[] }

export type Relay = { id: string; from: string; to: string } // waiting: when `from` is done

export type AgentAsk = { request_id: string; tool: string; input: string }

export type ClipLog = { on: boolean; days: number; most_bytes: number }

export type ServerEvent =
  | { type: 'agent_muted'; muted: boolean }
  | { type: 'agent_bunch'; held: number | null }
  | { type: 'agent_relays'; relays: Relay[] }
  | { type: 'agent_asks'; asks: AgentAsk[] }
  | ({ type: 'clips_status' } & ClipLog)
  | { type: 'screen_wanted' }
  | { type: 'snapshot'; tabs: Tab[]; agent: { log: AgentLine[]; busy: boolean; muted?: boolean; asks?: AgentAsk[]; bunch?: number | null; relays?: Relay[] }; scratch: ScratchItem[] }
  | { type: 'scratch'; items: ScratchItem[]; current: string; show: boolean }
  | { type: 'agent_line'; line: AgentLine }
  | { type: 'agent_busy'; busy: boolean }
  | { type: 'voice'; activity: Activity }
  | { type: 'caption'; text: string } // what the operator is saying now, before it is a message
  | { type: 'show_canvas' }
  | CanvasEvent
  | { type: 'tab'; tab: Tab }
  | { type: 'state'; tab: Summary }
  | { type: 'closed'; id: string }
  | { type: 'focus'; id: string; show?: boolean }
  | { type: 'sessions'; key: string; sessions: Row[] }
  | { type: 'message'; id: string; message: Message }
  | { type: 'delivery'; id: string; message_id: string; delivery: Delivery }
  | { type: 'discarded'; id: string; message_id: string }
  | { type: 'delta'; id: string; text: string }
  | { type: 'tool_result'; id: string; tool_id: string; text: string; error: boolean }
  | { type: 'turn_end'; id: string; error: string }
  | { type: 'ask'; id: string; request: Ask }
  | { type: 'answered'; id: string; request_id: string }
  | { type: 'error'; text: string }
