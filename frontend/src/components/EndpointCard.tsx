type EndpointCardProps = {
  method: 'GET' | 'POST'
  path: string
  title: string
  description: string
}

const methodClasses: Record<EndpointCardProps['method'], string> = {
  GET: 'border-emerald-300 bg-emerald-100 text-emerald-900',
  POST: 'border-amber-300 bg-amber-100 text-amber-900',
}

export default function EndpointCard({ method, path, title, description }: EndpointCardProps) {
  return (
    <article className="rounded-[1.5rem] border border-slate-200 bg-slate-50/80 p-5 transition-transform duration-300 hover:-translate-y-1 hover:shadow-[0_16px_40px_rgba(15,23,42,0.08)]">
      <div className="flex items-start justify-between gap-3">
        <span
          className={`rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.18em] ${methodClasses[method]}`}
        >
          {method}
        </span>
        <p className="font-mono text-xs leading-5 text-slate-500">{path}</p>
      </div>
      <h3 className="mt-4 text-lg font-semibold text-slate-950">{title}</h3>
      <p className="mt-2 text-sm leading-6 text-slate-700">{description}</p>
    </article>
  )
}
