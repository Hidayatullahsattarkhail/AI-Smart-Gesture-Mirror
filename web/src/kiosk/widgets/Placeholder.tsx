export function Placeholder({ label, text }: { label: string; text: string }) {
  return (
    <div className="flex h-full flex-col">
      <span className="widget-label">{label}</span>
      <div className="flex flex-1 items-center">
        <span style={{ fontSize: '11cqh', color: 'var(--faint)', lineHeight: 1.4 }}>{text}</span>
      </div>
    </div>
  )
}
