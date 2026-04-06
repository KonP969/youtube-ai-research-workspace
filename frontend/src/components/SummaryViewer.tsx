import ReactMarkdown from 'react-markdown'
import type { PreviewResponse } from '../lib/api'

type SummaryViewerProps = {
  preview: PreviewResponse | null
  isLoading: boolean
  error: string | null
  emptyMessage: string
}

function renderPlainPreview(preview: PreviewResponse) {
  return (
    <pre className="max-h-[30rem] overflow-auto rounded-[1.5rem] border border-slate-200 bg-slate-950 p-4 font-mono text-xs leading-6 whitespace-pre-wrap text-slate-200">
      {preview.content}
    </pre>
  )
}

function renderMarkdownPreview(preview: PreviewResponse) {
  return (
    <div className="max-h-[30rem] overflow-auto rounded-[1.5rem] border border-slate-200 bg-slate-50/80 p-5">
      <div className="space-y-4 text-sm leading-7 text-slate-800">
        <ReactMarkdown
          components={{
            h1: ({ children }) => (
              <h1 className="text-2xl font-semibold tracking-[-0.04em] text-slate-950">{children}</h1>
            ),
            h2: ({ children }) => (
              <h2 className="pt-3 text-lg font-semibold text-slate-950">{children}</h2>
            ),
            p: ({ children }) => <p className="text-sm leading-7 text-slate-700">{children}</p>,
            ul: ({ children }) => <ul className="space-y-2 pl-5">{children}</ul>,
            li: ({ children }) => <li className="list-disc text-sm leading-7 text-slate-700">{children}</li>,
            strong: ({ children }) => <strong className="font-semibold text-slate-950">{children}</strong>,
            code: ({ children }) => (
              <code className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[0.88em] text-slate-900">
                {children}
              </code>
            ),
          }}
        >
          {preview.content}
        </ReactMarkdown>
      </div>
    </div>
  )
}

export default function SummaryViewer({
  preview,
  isLoading,
  error,
  emptyMessage,
}: SummaryViewerProps) {
  if (error) {
    return (
      <p className="mt-5 rounded-[1.5rem] border border-rose-300 bg-rose-50 px-4 py-4 text-sm text-rose-800">
        {error}
      </p>
    )
  }

  if (isLoading) {
    return (
      <p className="mt-5 rounded-[1.5rem] border border-slate-200 bg-slate-50 px-4 py-4 text-sm text-slate-600">
        Loading preview...
      </p>
    )
  }

  if (!preview) {
    return (
      <div className="mt-5 rounded-[1.5rem] border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-sm leading-6 text-slate-600">
        {emptyMessage}
      </div>
    )
  }

  return (
    <div className="mt-5 space-y-4">
      <div className="rounded-[1.5rem] border border-slate-200 bg-slate-50/80 p-4">
        <p className="break-words text-sm font-semibold leading-6 text-slate-950">{preview.title}</p>
        <p className="mt-2 break-all font-mono text-xs text-slate-500">{preview.filename}</p>
      </div>
      {preview.kind === 'summary_md' ? renderMarkdownPreview(preview) : renderPlainPreview(preview)}
    </div>
  )
}
