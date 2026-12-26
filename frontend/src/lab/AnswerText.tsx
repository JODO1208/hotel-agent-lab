import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** An answer of the front desk, formatted as the guest saw it. Raw HTML from the model is not rendered. */
export function AnswerText({ text, className = '' }: { text: string; className?: string }) {
  return <div className={`prose-lumen ${className}`}><Markdown remarkPlugins={[remarkGfm]}>{text}</Markdown></div>
}
