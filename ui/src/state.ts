import type { Activity, AgentAsk, Relay, ClipLog, ScratchItem, AgentLine, CanvasEvent, Message, Row, ServerEvent, Tab } from './types'

export type State = {
  tabs: Tab[]
  active: string | null
  sessions: Row[] | null
  listKey: string
  turns: number // finished turns, so the session list knows when to reload
  errors: string[]
  agent: { log: AgentLine[]; busy: boolean; muted?: boolean; asks?: AgentAsk[]; bunch?: number | null; relays?: Relay[] }
  activity: Activity // who talks, while voice is on
  caption: string // the words of the operator's speech as they are heard; empty when none
  canvasShown: number // counts the agent's requests to show the canvas
  scratch: { items: ScratchItem[]; current: string; shown: number; fresh: boolean } // fresh: not yet looked at
  focused: number // counts the operator's requests to see a chat, which close the canvas
  clips: ClipLog | null // the audio log; null when the server has none
  screenWanted: boolean // the server wants to know what is in front
}

export const initial: State = { tabs: [], active: null, sessions: null, listKey: '', turns: 0, errors: [], agent: { log: [], busy: false }, focused: 0, canvasShown: 0, scratch: { items: [], current: '', shown: 0, fresh: false }, activity: 'off', caption: '', clips: null, screenWanted: false }

export type Action =
  | Exclude<ServerEvent, CanvasEvent>
  | { type: 'select'; id: string }
  | { type: 'listing'; key: string }
  | { type: 'dismiss'; index: number }
  | { type: 'scratch_select'; id: string }
  | { type: 'scratch_seen' }
  | { type: 'seen'; ids: string[] } // sessions in view in the split: their news is read

function change(state: State, id: string, edit: (tab: Tab) => Tab): State {
  return { ...state, tabs: state.tabs.map(tab => (tab.id === id ? edit(tab) : tab)) }
}

function withResult(messages: Message[], toolId: string, result: string, error: boolean): Message[] {
  return messages.map(message => ({
    ...message,
    blocks: message.blocks.map(block =>
      block.type === 'tool' && block.id === toolId ? { ...block, result, error } : block,
    ),
  }))
}

export function reduce(state: State, action: Action): State {
  switch (action.type) {
    case 'snapshot':
      return {
        ...state,
        tabs: action.tabs,
        clips: null, // its status follows, if this server has the log
        screenWanted: false, // asked for again, if this server can use it
        agent: action.agent,
        scratch: { ...state.scratch, items: action.scratch },
        active: action.tabs.some(t => t.id === state.active) ? state.active : (action.tabs[0]?.id ?? null),
      }
    case 'tab': {
      const known = state.tabs.some(t => t.id === action.tab.id)
      return {
        ...state,
        tabs: known ? state.tabs.map(t => (t.id === action.tab.id ? action.tab : t)) : [...state.tabs, action.tab],
      }
    }
    case 'state':
      return change(state, action.tab.id, tab => ({ ...tab, ...action.tab }))
    case 'closed': {
      const tabs = state.tabs.filter(t => t.id !== action.id)
      return {
        ...state,
        tabs,
        active: state.active === action.id ? (tabs.at(-1)?.id ?? null) : state.active,
        turns: state.turns + 1, // the session may be deleted, so the list reloads
      }
    }
    case 'focus':
    case 'select':
      return {
        ...change(state, action.id, tab => ({ ...tab, unread: false })),
        active: action.id,
        focused: state.focused + (action.type === 'focus' && action.show ? 1 : 0),
      }
    case 'seen': {
      if (!state.tabs.some(t => t.unread && action.ids.includes(t.id))) return state
      return { ...state, tabs: state.tabs.map(t => (t.unread && action.ids.includes(t.id) ? { ...t, unread: false } : t)) }
    }
    case 'screen_wanted':
      return { ...state, screenWanted: true }
    case 'clips_status':
      return { ...state, clips: { on: action.on, days: action.days, most_bytes: action.most_bytes } }
    case 'agent_asks':
      return { ...state, agent: { ...state.agent, asks: action.asks } }
    case 'agent_relays':
      return { ...state, agent: { ...state.agent, relays: action.relays } }
    case 'agent_bunch':
      return { ...state, agent: { ...state.agent, bunch: action.held } }
    case 'agent_muted':
      return { ...state, agent: { ...state.agent, muted: action.muted } }
    case 'agent_line':
      // the message takes the place of the caption
      return { ...state, caption: action.line.who === 'operator' ? '' : state.caption, agent: { ...state.agent, log: [...state.agent.log, action.line] } }
    case 'voice':
      return { ...state, activity: action.activity, caption: action.activity === 'off' ? '' : state.caption }
    case 'caption':
      return { ...state, caption: action.text }
    case 'scratch':
      return {
        ...state,
        scratch: {
          items: action.items,
          current: action.current,
          shown: state.scratch.shown + (action.show ? 1 : 0),
          fresh: true,
        },
      }
    case 'scratch_select':
      return { ...state, scratch: { ...state.scratch, current: action.id } }
    case 'scratch_seen':
      return { ...state, scratch: { ...state.scratch, fresh: false } }
    case 'show_canvas':
      return { ...state, canvasShown: state.canvasShown + 1 }
    case 'agent_busy':
      return { ...state, agent: { ...state.agent, busy: action.busy } }
    case 'listing':
      // the old rows stay while a refresh loads
      return { ...state, listKey: action.key }
    case 'sessions':
      return action.key === state.listKey ? { ...state, sessions: action.sessions } : state
    case 'message':
      return change(state, action.id, tab => ({
        ...tab,
        messages: [...tab.messages, action.message],
        draft: action.message.role === 'assistant' ? '' : tab.draft,
      }))
    case 'delivery':
      return change(state, action.id, tab => {
        const found = tab.messages.find(m => m.id === action.message_id)
        if (!found) return tab
        const now = { ...found, delivery: action.delivery }
        const messages =
          action.delivery === 'read'
            ? [...tab.messages.filter(m => m !== found), now] // where Claude read it
            : tab.messages.map(m => (m === found ? now : m))
        return { ...tab, messages }
      })
    case 'discarded':
      return change(state, action.id, tab => ({ ...tab, messages: tab.messages.filter(m => m.id !== action.message_id) }))
    case 'delta':
      return change(state, action.id, tab => ({ ...tab, draft: tab.draft + action.text }))
    case 'tool_result':
      return change(state, action.id, tab => ({
        ...tab,
        messages: withResult(tab.messages, action.tool_id, action.text, action.error),
      }))
    case 'turn_end':
      return {
        ...change(state, action.id, tab => ({ ...tab, draft: '', unread: state.active !== tab.id })),
        turns: state.turns + 1,
      }
    case 'ask':
      return change(state, action.id, tab => ({ ...tab, asks: [...tab.asks, action.request] }))
    case 'answered':
      return change(state, action.id, tab => ({
        ...tab,
        asks: tab.asks.filter(a => a.request_id !== action.request_id),
      }))
    case 'error':
      return { ...state, errors: [...state.errors, action.text] }
    case 'dismiss':
      return { ...state, errors: state.errors.filter((_, i) => i !== action.index) }
  }
}
