import { parts } from './links'

/** Text with its web addresses as links, which open in a new tab. */
export function Linked({ text }: { text: string }) {
  return parts(text).map((part, i) =>
    part.href ? (
      <a key={i} href={part.href} target="_blank" rel="noopener noreferrer" onClick={event => event.stopPropagation()}>
        {part.text}
      </a>
    ) : (
      part.text
    ),
  )
}
