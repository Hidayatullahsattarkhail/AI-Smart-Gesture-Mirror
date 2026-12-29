/** Slow-moving radial glows behind everything. Pure CSS animation; transparent in the mono theme. */
export function AuroraBackground() {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden>
      <div
        className="absolute rounded-full"
        style={{
          width: '70vmax',
          height: '70vmax',
          left: '-10vmax',
          top: '-20vmax',
          background: 'radial-gradient(closest-side, var(--glow), transparent 70%)',
          filter: 'blur(40px)',
          animation: 'aurora-drift-a 38s ease-in-out infinite',
        }}
      />
      <div
        className="absolute rounded-full"
        style={{
          width: '60vmax',
          height: '60vmax',
          right: '-15vmax',
          bottom: '-25vmax',
          background: 'radial-gradient(closest-side, var(--glow-2), transparent 70%)',
          filter: 'blur(50px)',
          animation: 'aurora-drift-b 46s ease-in-out infinite',
        }}
      />
      <div
        className="absolute inset-0"
        style={{ background: 'radial-gradient(ellipse at center, transparent 40%, rgba(0,0,0,0.55) 100%)' }}
      />
    </div>
  )
}
