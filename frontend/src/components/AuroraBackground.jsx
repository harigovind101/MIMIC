import { useEffect, useRef } from 'react'
import './AuroraBackground.css'

/**
 * Restrained Midnight-Navy Acoustic Backdrop:
 * Keeps workspace and auth screens clean and distraction-free,
 * rendering subtle acoustic contour ribbons only on the hero stage without floating shards.
 */
export default function AuroraBackground({ variant = 'default' }) {
  const canvasRef = useRef(null)
  const pointerRef = useRef({ x: 0, y: 0, tx: 0, ty: 0 })
  const isHero = variant === 'hero'

  useEffect(() => {
    if (!isHero) return undefined
    const canvas = canvasRef.current
    if (!canvas) return undefined
    const ctx = canvas.getContext('2d', { alpha: true })
    if (!ctx) return undefined

    const scaleFactor = 0.6
    let width = Math.max(360, Math.floor(window.innerWidth * scaleFactor))
    let height = Math.max(240, Math.floor(window.innerHeight * scaleFactor))
    canvas.width = width
    canvas.height = height

    let rafId = null
    let lastDraw = 0
    const frameInterval = 42 // ~24fps gentle subtle waveform lines on Hero

    const prefersReduced =
      typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    let cachedGrad = null
    function buildGradient() {
      const grad = ctx.createLinearGradient(0, height * 0.45, width, height)
      grad.addColorStop(0, 'rgba(139, 92, 246, 0.08)')
      grad.addColorStop(0.5, 'rgba(167, 139, 250, 0.16)')
      grad.addColorStop(1, 'rgba(99, 102, 241, 0.09)')
      cachedGrad = grad
    }
    buildGradient()

    function onResize() {
      width = Math.max(360, Math.floor(window.innerWidth * scaleFactor))
      height = Math.max(240, Math.floor(window.innerHeight * scaleFactor))
      canvas.width = width
      canvas.height = height
      buildGradient()
    }

    function onMouseMove(e) {
      pointerRef.current.tx = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 1.4
      pointerRef.current.ty = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 1.4
    }

    function project(x, y, z, camX, camY) {
      const fov = 560 * scaleFactor
      const depth = Math.max(90, z)
      const scale = fov / depth
      return {
        sx: width * 0.5 + (x - camX) * scale,
        sy: height * 0.5 + (y - camY) * scale,
      }
    }

    function drawFrame(t) {
      const p = pointerRef.current
      p.x += (p.tx - p.x) * 0.06
      p.y += (p.ty - p.y) * 0.06

      ctx.clearRect(0, 0, width, height)
      const camX = p.x * 42
      const camY = p.y * 24

      const rows = 8
      const cols = 20
      ctx.strokeStyle = cachedGrad
      ctx.lineWidth = 1

      for (let r = 0; r < rows; r++) {
        const z = 240 + r * 72
        ctx.globalAlpha = Math.max(0.12, 0.68 - r * 0.075)
        ctx.beginPath()
        for (let c = 0; c <= cols; c++) {
          const normX = c / cols - 0.5
          const wx = normX * 1500
          const wave =
            Math.sin(normX * 6 + t * 0.9 + r * 0.45) * 20 +
            Math.cos(normX * 2.8 - t * 0.6 + r * 0.3) * 11
          const wy = 210 + wave - r * 10
          const pt = project(wx, wy, z, camX, camY)
          if (c === 0) ctx.moveTo(pt.sx, pt.sy)
          else ctx.lineTo(pt.sx, pt.sy)
        }
        ctx.stroke()
      }
    }

    function render(now) {
      if (!document.hidden && now - lastDraw >= frameInterval) {
        lastDraw = now
        drawFrame(now * 0.00075)
      }
      rafId = requestAnimationFrame(render)
    }

    function onVisibilityChange() {
      if (!document.hidden && !prefersReduced && rafId === null) {
        lastDraw = 0
        rafId = requestAnimationFrame(render)
      }
    }

    window.addEventListener('resize', onResize, { passive: true })
    window.addEventListener('mousemove', onMouseMove, { passive: true })
    document.addEventListener('visibilitychange', onVisibilityChange)

    drawFrame(0)
    if (!prefersReduced) {
      rafId = requestAnimationFrame(render)
    }

    return () => {
      if (rafId !== null) cancelAnimationFrame(rafId)
      window.removeEventListener('resize', onResize)
      window.removeEventListener('mousemove', onMouseMove)
      document.removeEventListener('visibilitychange', onVisibilityChange)
    }
  }, [isHero])

  return (
    <div className={`studio-backdrop backdrop-${variant}`} aria-hidden="true">
      <div className="backdrop-mist mist-top" />
      <div className="backdrop-mist mist-left" />
      {isHero && <canvas ref={canvasRef} className="spatial-3d-canvas" />}
      <div className="backdrop-vignette" />
    </div>
  )
}
