import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { playInteractiveFoleyHit, stopFoleyLoop } from '../utils/soundSynth'
import SoundWaveform from './SoundWaveform'
import { IconArrowRight, IconSparkles, IconVolume, IconWaveform } from './Icons'
import './InteractiveSoundboard.css'

const PADS = [
  { keyNum: '1', id: 'footstep', label: 'Footstep', detail: 'Shoe Heel & Grit', color: '#818cf8' },
  { keyNum: '2', id: 'kick', label: 'Soccer Kick', detail: 'Leather Strike', color: '#f472b6' },
  { keyNum: '3', id: 'door', label: 'Door Creak', detail: 'Latch & Hinge', color: '#c084fc' },
  { keyNum: '4', id: 'rain', label: 'Rain Splash', detail: 'Water Droplets', color: '#38bdf8' },
  { keyNum: '5', id: 'car', label: 'Engine Rev', detail: 'Low Throttle Sweep', color: '#34d399' },
  { keyNum: '6', id: 'slam', label: 'Heavy Slam', detail: 'Impact & Sub Thud', color: '#fbbf24' },
]

const SURFACES = [
  { id: 'concrete', name: 'Concrete', acoustics: 'Tight transient • 1.65kHz grit' },
  { id: 'wood', name: 'Wood Floor', acoustics: 'Warm resonance • 760Hz body' },
  { id: 'grass', name: 'Grass Turf', acoustics: 'Damped thud • soft scatter' },
  { id: 'wet', name: 'Wet Street', acoustics: 'Bright shimmer • splash tail' },
]

const QUICK_PROMPTS = [
  'Footsteps running on wet pavement',
  'Hard soccer kick on turf field',
  'Heavy wooden door creak and slam',
  'Sports car engine accelerating indoors',
]

function inferPromptSynthesis(text) {
  const q = text.toLowerCase()
  const surface = q.includes('wet') || q.includes('rain') || q.includes('puddle') || q.includes('splash')
    ? 'wet'
    : q.includes('wood') || q.includes('door') || q.includes('floor')
      ? 'wood'
      : q.includes('grass') || q.includes('turf') || q.includes('field')
        ? 'grass'
        : 'concrete'

  if (q.includes('footstep') || q.includes('walk') || q.includes('step') || q.includes('run')) {
    return { padId: 'footstep', surface, action: 'Footstep Motion', conf: '94.6%' }
  }
  if (q.includes('kick') || q.includes('ball') || q.includes('soccer') || q.includes('sport')) {
    return { padId: 'kick', surface: surface === 'concrete' ? 'grass' : surface, action: 'Ball Impact Strike', conf: '93.4%' }
  }
  if (q.includes('door') || q.includes('latch') || q.includes('hinge') || q.includes('slam')) {
    return { padId: q.includes('slam') ? 'slam' : 'door', surface: surface === 'concrete' ? 'wood' : surface, action: 'Door Mechanism', conf: '91.8%' }
  }
  if (q.includes('car') || q.includes('engine') || q.includes('drive') || q.includes('motor')) {
    return { padId: 'car', surface: 'concrete', action: 'Vehicle Motion', conf: '92.7%' }
  }
  if (q.includes('rain') || q.includes('water') || q.includes('splash') || q.includes('storm')) {
    return { padId: 'rain', surface: 'wet', action: 'Rainfall & Splash', conf: '96.2%' }
  }
  return { padId: 'footstep', surface, action: 'Footstep Motion', conf: '94.6%' }
}

export default function InteractiveSoundboard() {
  const navigate = useNavigate()
  const canvasRef = useRef(null)
  const wrapperRef = useRef(null)
  const ringsRef = useRef([])
  const barsRef = useRef(Array.from({ length: 28 }, () => 0.14))

  const [surface, setSurface] = useState('concrete')
  const [activePad, setActivePad] = useState(null)
  const [logs, setLogs] = useState([
    'Engine ready — press keys 1–6 or click any pad to trigger Web Audio Foley.',
  ])
  const [promptInput, setPromptInput] = useState(QUICK_PROMPTS[0])
  const [synthPreview, setSynthPreview] = useState(null)

  const triggerPad = useCallback(
    (pad, overrideSurface = null) => {
      stopFoleyLoop()
      const surf = overrideSurface || surface
      playInteractiveFoleyHit(pad.id, surf)
      setActivePad(pad.id)

      ringsRef.current.push({
        r: 12,
        maxR: 135,
        alpha: 0.95,
        color: pad.color,
      })
      barsRef.current = barsRef.current.map((_, idx) => {
        const dist = Math.abs(idx - 14) / 14
        return Math.min(1, 0.35 + (1 - dist * 0.6) * (0.4 + ((idx * 17) % 10) / 16))
      })

      const stamp = new Date().toLocaleTimeString([], {
        minute: '2-digit',
        second: '2-digit',
      })
      setLogs((prev) => [
        `[${stamp}] ONSET -> ${pad.label.toUpperCase()} (${surf}) • 48kHz Locked`,
        ...prev.slice(0, 3),
      ])

      setTimeout(() => {
        setActivePad((curr) => (curr === pad.id ? null : curr))
      }, 240)
    },
    [surface]
  )

  // Keyboard shortcuts 1–6 when section in view / not typing
  useEffect(() => {
    function onKeyDown(e) {
      const tag = document.activeElement?.tagName?.toLowerCase()
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return
      const match = PADS.find((p) => p.keyNum === e.key)
      if (match) {
        triggerPad(match)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [triggerPad])

  // Lightweight IntersectionObserver-paused Canvas Cymatic Visualizer
  useEffect(() => {
    const canvas = canvasRef.current
    const wrap = wrapperRef.current
    if (!canvas || !wrap) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    let visible = true
    let rafId = 0

    const observer = new IntersectionObserver(
      (entries) => {
        visible = Boolean(entries[0]?.isIntersecting)
      },
      { threshold: 0.05 }
    )
    observer.observe(wrap)

    function draw(now) {
      if (visible && !document.hidden) {
        const w = canvas.width
        const h = canvas.height
        const cx = w * 0.5
        const cy = h * 0.44

        ctx.clearRect(0, 0, w, h)

        // Subtle center orb glow
        const grad = ctx.createRadialGradient(cx, cy, 4, cx, cy, 96)
        grad.addColorStop(0, 'rgba(139, 92, 246, 0.35)')
        grad.addColorStop(1, 'rgba(139, 92, 246, 0)')
        ctx.fillStyle = grad
        ctx.beginPath()
        ctx.arc(cx, cy, 96, 0, Math.PI * 2)
        ctx.fill()

        // Expanding trigger rings
        const nextRings = []
        for (const ring of ringsRef.current) {
          ring.r += 3.2
          ring.alpha *= 0.94
          if (ring.alpha > 0.03 && ring.r < ring.maxR) {
            nextRings.push(ring)
            ctx.beginPath()
            ctx.arc(cx, cy, ring.r, 0, Math.PI * 2)
            ctx.strokeStyle = ring.color
            ctx.globalAlpha = ring.alpha
            ctx.lineWidth = 2
            ctx.stroke()
          }
        }
        ringsRef.current = nextRings
        ctx.globalAlpha = 1

        // Core pulse circle
        const pulse = 14 + Math.sin(now * 0.004) * 3
        ctx.beginPath()
        ctx.arc(cx, cy, pulse, 0, Math.PI * 2)
        ctx.fillStyle = 'rgba(196, 181, 253, 0.78)'
        ctx.fill()

        // Reactive bottom spectrum bars
        const bars = barsRef.current
        const barW = (w - 36) / bars.length
        for (let i = 0; i < bars.length; i += 1) {
          const idleTarget = 0.12 + 0.06 * Math.abs(Math.sin(now * 0.002 + i * 0.4))
          bars[i] += (idleTarget - bars[i]) * 0.09
          const bh = Math.max(4, bars[i] * 56)
          const bx = 18 + i * barW
          const by = h - 12 - bh
          ctx.fillStyle = i % 2 === 0 ? 'rgba(139, 92, 246, 0.85)' : 'rgba(165, 180, 252, 0.7)'
          ctx.fillRect(bx, by, Math.max(3, barW - 3), bh)
        }
      }
      rafId = requestAnimationFrame(draw)
    }

    rafId = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(rafId)
      observer.disconnect()
    }
  }, [])

  function handleSynthesizePrompt(e) {
    e.preventDefault()
    if (!promptInput.trim()) return
    const parsed = inferPromptSynthesis(promptInput)
    setSurface(parsed.surface)
    const pad = PADS.find((p) => p.id === parsed.padId) || PADS[0]
    triggerPad(pad, parsed.surface)
    setSynthPreview({
      prompt: promptInput.trim(),
      action: parsed.action,
      confidence: parsed.conf,
      surface: parsed.surface,
    })
  }

  const activeSurfaceObj = SURFACES.find((s) => s.id === surface) || SURFACES[0]

  return (
    <div ref={wrapperRef} className="soundboard-shell glass-panel">
      <div className="soundboard-head">
        <div>
          <span className="section-pill">INTERACTIVE FOLEY SOUNDBOARD</span>
          <h3 className="chrome-display">Play the AI Foley Synthesizer Live</h3>
          <p>
            Switch acoustic materials, press keys <kbd>1</kbd>–<kbd>6</kbd>, or test a text prompt to trigger real-time Web Audio effects.
          </p>
        </div>

        <div className="soundboard-surface-select">
          {SURFACES.map((sf) => (
            <button
              key={sf.id}
              type="button"
              className={`sb-surf-btn ${surface === sf.id ? 'is-active' : ''}`}
              onClick={() => setSurface(sf.id)}
            >
              {sf.name}
            </button>
          ))}
        </div>
      </div>

      <div className="soundboard-grid">
        {/* 6 Tactile Kinetic Pads */}
        <div className="sb-pads-grid">
          {PADS.map((pad) => {
            const isActive = activePad === pad.id
            return (
              <button
                key={pad.id}
                type="button"
                className={`sb-pad-card ${isActive ? 'is-hit' : ''}`}
                style={{ '--pad-accent': pad.color }}
                onClick={() => triggerPad(pad)}
              >
                <div className="sb-pad-top">
                  <span className="sb-key-badge">{pad.keyNum}</span>
                  <IconVolume size={15} />
                </div>
                <div className="sb-pad-meta">
                  <strong>{pad.label}</strong>
                  <small>{pad.detail}</small>
                </div>
                <span className="sb-pad-ripple" aria-hidden="true" />
              </button>
            )
          })}
        </div>

        {/* Center/Right Live Canvas Cymatic Spectrum + Telemetry Feed */}
        <div className="sb-visualizer-col">
          <div className="sb-canvas-box">
            <div className="sb-canvas-label">
              <span>
                <IconWaveform size={13} /> CYMATIC SPECTRUM
              </span>
              <small>{activeSurfaceObj.acoustics}</small>
            </div>
            <canvas ref={canvasRef} width={360} height={190} className="sb-cymatic-canvas" />
          </div>

          <div className="sb-telemetry-log" aria-live="polite">
            {logs.map((entry, idx) => (
              <div key={`${entry}-${idx}`} className={`sb-log-line ${idx === 0 ? 'is-latest' : ''}`}>
                {entry}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Interactive Prompt-to-Foley Mini Bar */}
      <form className="sb-prompt-bar" onSubmit={handleSynthesizePrompt}>
        <div className="sb-prompt-input-wrap">
          <IconSparkles size={15} />
          <input
            type="text"
            value={promptInput}
            onChange={(e) => setPromptInput(e.target.value)}
            placeholder="Describe a sound action (e.g., Footsteps running on wet pavement)..."
            aria-label="Test a Foley prompt"
          />
        </div>

        <button type="submit" className="btn-glow sb-synth-btn">
          Synthesize Preview
        </button>

        <button
          type="button"
          className="btn-glass sb-upload-btn"
          onClick={() => navigate('/upload')}
        >
          Upload Video <IconArrowRight size={14} />
        </button>
      </form>

      <div className="sb-quick-prompts">
        {QUICK_PROMPTS.map((qp) => (
          <button
            key={qp}
            type="button"
            className="sb-qp-chip"
            onClick={() => {
              setPromptInput(qp)
              const parsed = inferPromptSynthesis(qp)
              setSurface(parsed.surface)
              const pad = PADS.find((p) => p.id === parsed.padId) || PADS[0]
              triggerPad(pad, parsed.surface)
              setSynthPreview({
                prompt: qp,
                action: parsed.action,
                confidence: parsed.conf,
                surface: parsed.surface,
              })
            }}
          >
            {qp}
          </button>
        ))}
      </div>

      {synthPreview && (
        <div className="sb-synth-result">
          <div className="sb-synth-badges">
            <span className="sb-res-pill">Action: {synthPreview.action}</span>
            <span className="sb-res-pill is-green">Confidence: {synthPreview.confidence}</span>
            <span className="sb-res-pill">Surface: {synthPreview.surface}</span>
          </div>
          <SoundWaveform bars={34} height={32} active colorVariant="purple" />
        </div>
      )}
    </div>
  )
}
