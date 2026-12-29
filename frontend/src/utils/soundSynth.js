// Synchronized Web Audio API Foley engine for continuous, animation-matched browser previews

let sharedAudioCtx = null
let activeCleanup = null
let activeMasterGain = null

function getAudioContext() {
  if (typeof window === 'undefined') return null
  const Ctx = window.AudioContext || window.webkitAudioContext
  if (!Ctx) return null
  if (!sharedAudioCtx) {
    sharedAudioCtx = new Ctx()
  }
  if (sharedAudioCtx.state === 'suspended') {
    sharedAudioCtx.resume().catch(() => {})
  }
  return sharedAudioCtx
}

function createNoiseBuffer(ctx, seconds = 1.0) {
  const length = Math.max(1, Math.floor(ctx.sampleRate * seconds))
  const buffer = ctx.createBuffer(1, length, ctx.sampleRate)
  const data = buffer.getChannelData(0)
  for (let i = 0; i < length; i++) {
    data[i] = Math.random() * 2 - 1
  }
  return buffer
}

function triggerFootstep(ctx, dest, when) {
  // Low heel thump
  const osc = ctx.createOscillator()
  const oscGain = ctx.createGain()
  osc.type = 'triangle'
  osc.frequency.setValueAtTime(125, when)
  osc.frequency.exponentialRampToValueAtTime(44, when + 0.09)
  oscGain.gain.setValueAtTime(0.45, when)
  oscGain.gain.exponentialRampToValueAtTime(0.001, when + 0.12)
  osc.connect(oscGain)
  oscGain.connect(dest)
  osc.start(when)
  osc.stop(when + 0.13)

  // Crisp pavement grit burst
  const noise = ctx.createBufferSource()
  noise.buffer = createNoiseBuffer(ctx, 0.08)
  const filter = ctx.createBiquadFilter()
  filter.type = 'bandpass'
  filter.frequency.value = 1400
  filter.Q.value = 1.1
  const nGain = ctx.createGain()
  nGain.gain.setValueAtTime(0.18, when)
  nGain.gain.exponentialRampToValueAtTime(0.001, when + 0.08)
  noise.connect(filter)
  filter.connect(nGain)
  nGain.connect(dest)
  noise.start(when)
}

function triggerSoccerKick(ctx, dest, when) {
  // Match ProjectThumb.css kickSwing impact at 18% of 1.8s = +0.324s
  const kickAt = when + 0.32
  const osc = ctx.createOscillator()
  const gain = ctx.createGain()
  osc.type = 'sine'
  osc.frequency.setValueAtTime(155, kickAt)
  osc.frequency.exponentialRampToValueAtTime(38, kickAt + 0.2)
  gain.gain.setValueAtTime(0.65, kickAt)
  gain.gain.exponentialRampToValueAtTime(0.001, kickAt + 0.25)
  osc.connect(gain)
  gain.connect(dest)
  osc.start(kickAt)
  osc.stop(kickAt + 0.26)

  // Grass whoosh right at kick impact
  const noise = ctx.createBufferSource()
  noise.buffer = createNoiseBuffer(ctx, 0.16)
  const filter = ctx.createBiquadFilter()
  filter.type = 'bandpass'
  filter.frequency.value = 950
  const nGain = ctx.createGain()
  nGain.gain.setValueAtTime(0.16, kickAt)
  nGain.gain.exponentialRampToValueAtTime(0.001, kickAt + 0.16)
  noise.connect(filter)
  filter.connect(nGain)
  nGain.connect(dest)
  noise.start(kickAt)

  // Secondary ball landing bounce at 72% of 1.8s = +1.30s
  const bounceTime = when + 1.3
  const bOsc = ctx.createOscillator()
  const bGain = ctx.createGain()
  bOsc.type = 'sine'
  bOsc.frequency.setValueAtTime(120, bounceTime)
  bOsc.frequency.exponentialRampToValueAtTime(42, bounceTime + 0.12)
  bGain.gain.setValueAtTime(0.32, bounceTime)
  bGain.gain.exponentialRampToValueAtTime(0.001, bounceTime + 0.14)
  bOsc.connect(bGain)
  bGain.connect(dest)
  bOsc.start(bounceTime)
  bOsc.stop(bounceTime + 0.15)
}

function triggerDoorCreak(ctx, dest, when) {
  // Door starts swinging open at 15% of 2.2s = +0.33s
  const latch = ctx.createOscillator()
  const lGain = ctx.createGain()
  latch.type = 'square'
  latch.frequency.setValueAtTime(540, when + 0.24)
  latch.frequency.exponentialRampToValueAtTime(180, when + 0.28)
  lGain.gain.setValueAtTime(0.18, when + 0.24)
  lGain.gain.exponentialRampToValueAtTime(0.001, when + 0.29)
  latch.connect(lGain)
  lGain.connect(dest)
  latch.start(when + 0.24)
  latch.stop(when + 0.3)

  // Hinge creak during open swing (0.35s - 1.55s)
  const osc = ctx.createOscillator()
  const gain = ctx.createGain()
  osc.type = 'sawtooth'
  osc.frequency.setValueAtTime(195, when + 0.35)
  osc.frequency.linearRampToValueAtTime(285, when + 0.95)
  osc.frequency.linearRampToValueAtTime(170, when + 1.45)
  const filter = ctx.createBiquadFilter()
  filter.type = 'lowpass'
  filter.frequency.value = 680
  gain.gain.setValueAtTime(0.001, when + 0.34)
  gain.gain.linearRampToValueAtTime(0.14, when + 0.55)
  gain.gain.exponentialRampToValueAtTime(0.001, when + 1.5)
  osc.connect(filter)
  filter.connect(gain)
  gain.connect(dest)
  osc.start(when + 0.34)
  osc.stop(when + 1.55)

  // Closing door shut thud at 3.9s (end of 2.2s open + 1.7s close)
  const shut = ctx.createOscillator()
  const sGain = ctx.createGain()
  shut.type = 'triangle'
  shut.frequency.setValueAtTime(110, when + 3.92)
  shut.frequency.exponentialRampToValueAtTime(42, when + 4.05)
  sGain.gain.setValueAtTime(0.32, when + 3.92)
  sGain.gain.exponentialRampToValueAtTime(0.001, when + 4.08)
  shut.connect(sGain)
  sGain.connect(dest)
  shut.start(when + 3.92)
  shut.stop(when + 4.1)
}

export function stopFoleyLoop() {
  if (activeCleanup) {
    activeCleanup()
    activeCleanup = null
  }
  activeMasterGain = null
}

export function updateFoleyLoopVolume(volume = 0.8) {
  if (activeMasterGain && sharedAudioCtx) {
    activeMasterGain.gain.setTargetAtTime(
      Math.max(0, Math.min(1, volume)),
      sharedAudioCtx.currentTime,
      0.04
    )
  }
}

export function startFoleyLoop(themeOrPreset = 'walking', { volume = 0.8 } = {}) {
  stopFoleyLoop()
  const ctx = getAudioContext()
  if (!ctx) return

  const master = ctx.createGain()
  master.gain.setValueAtTime(Math.max(0, Math.min(1, volume)), ctx.currentTime)
  master.connect(ctx.destination)
  activeMasterGain = master

  const key = String(themeOrPreset || 'walking').toLowerCase()
  const timers = []
  const persistentNodes = []

  if (key === 'rain') {
    const noise = ctx.createBufferSource()
    noise.buffer = createNoiseBuffer(ctx, 2.5)
    noise.loop = true
    const filter = ctx.createBiquadFilter()
    filter.type = 'bandpass'
    filter.frequency.value = 1750
    filter.Q.value = 0.6
    const rGain = ctx.createGain()
    rGain.gain.value = 0.24
    noise.connect(filter)
    filter.connect(rGain)
    rGain.connect(master)
    noise.start()
    persistentNodes.push(noise)
  } else if (key === 'car') {
    // Continuous low engine purr + tire noise
    const osc = ctx.createOscillator()
    osc.type = 'sawtooth'
    osc.frequency.value = 56
    const engFilter = ctx.createBiquadFilter()
    engFilter.type = 'lowpass'
    engFilter.frequency.value = 190
    const engGain = ctx.createGain()
    engGain.gain.value = 0.28
    osc.connect(engFilter)
    engFilter.connect(engGain)
    engGain.connect(master)
    osc.start()
    persistentNodes.push(osc)

    const roadNoise = ctx.createBufferSource()
    roadNoise.buffer = createNoiseBuffer(ctx, 2.0)
    roadNoise.loop = true
    const roadFilter = ctx.createBiquadFilter()
    roadFilter.type = 'lowpass'
    roadFilter.frequency.value = 420
    const roadGain = ctx.createGain()
    roadGain.gain.value = 0.14
    roadNoise.connect(roadFilter)
    roadFilter.connect(roadGain)
    roadGain.connect(master)
    roadNoise.start()
    persistentNodes.push(roadNoise)
  } else if (key === 'soccer' || key === 'kick') {
    triggerSoccerKick(ctx, master, ctx.currentTime + 0.05)
    const id = setInterval(() => {
      triggerSoccerKick(ctx, master, ctx.currentTime + 0.02)
    }, 1800)
    timers.push(id)
  } else if (key === 'door') {
    triggerDoorCreak(ctx, master, ctx.currentTime + 0.02)
    const id = setInterval(() => {
      triggerDoorCreak(ctx, master, ctx.currentTime + 0.02)
    }, 4400)
    timers.push(id)
  } else {
    // Walking cadence synced with 0.55s stride cycle
    triggerFootstep(ctx, master, ctx.currentTime + 0.03)
    const id = setInterval(() => {
      triggerFootstep(ctx, master, ctx.currentTime + 0.02)
    }, 550)
    timers.push(id)
  }

  activeCleanup = () => {
    timers.forEach((id) => clearInterval(id))
    persistentNodes.forEach((node) => {
      try {
        node.stop()
      } catch {
        // ignore if already stopped
      }
    })
    try {
      master.disconnect()
    } catch {
      // ignore disconnect errors
    }
  }
}

export function playFoleyPreview(preset = 'walking') {
  const ctx = getAudioContext()
  if (!ctx) return
  const master = ctx.createGain()
  master.gain.value = 0.85
  master.connect(ctx.destination)
  const key = String(preset || 'walking').toLowerCase()
  if (key === 'soccer' || key === 'kick') {
    triggerSoccerKick(ctx, master, ctx.currentTime + 0.02)
  } else if (key === 'door') {
    triggerDoorCreak(ctx, master, ctx.currentTime + 0.02)
  } else if (key === 'rain') {
    const noise = ctx.createBufferSource()
    noise.buffer = createNoiseBuffer(ctx, 0.9)
    const filter = ctx.createBiquadFilter()
    filter.type = 'bandpass'
    filter.frequency.value = 1750
    const g = ctx.createGain()
    g.gain.setValueAtTime(0.01, ctx.currentTime)
    g.gain.linearRampToValueAtTime(0.24, ctx.currentTime + 0.15)
    g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.9)
    noise.connect(filter)
    filter.connect(g)
    g.connect(master)
    noise.start()
  } else {
    triggerFootstep(ctx, master, ctx.currentTime + 0.02)
    triggerFootstep(ctx, master, ctx.currentTime + 0.36)
  }
}

export function dispatchSonicPulse(color = '#a855f7', amplitude = 1) {
  if (typeof window === 'undefined') return
  window.dispatchEvent(
    new CustomEvent('mimic:sonic-pulse', {
      detail: { color, amplitude, ts: performance.now() },
    })
  )
}

const SURFACE_TUNING = {
  concrete: { pitch: 1.0, filterFreq: 1650, decay: 1.0, grit: 0.24 },
  wood: { pitch: 0.82, filterFreq: 760, decay: 1.25, grit: 0.14 },
  grass: { pitch: 0.68, filterFreq: 980, decay: 0.85, grit: 0.34 },
  wet: { pitch: 1.15, filterFreq: 2450, decay: 1.35, grit: 0.4 },
}

export function playInteractiveFoleyHit(actionKey = 'footstep', surface = 'concrete') {
  const ctx = getAudioContext()
  if (!ctx) return { freq: 400 }

  const tune = SURFACE_TUNING[surface] || SURFACE_TUNING.concrete
  const now = ctx.currentTime + 0.01
  const master = ctx.createGain()
  master.gain.setValueAtTime(0.85, now)
  master.connect(ctx.destination)

  const key = String(actionKey).toLowerCase()
  let pulseColor

  if (key === 'kick' || key === 'soccer') {
    pulseColor = '#f472b6'
    const osc = ctx.createOscillator()
    const g = ctx.createGain()
    osc.type = 'sine'
    osc.frequency.setValueAtTime(165 * tune.pitch, now)
    osc.frequency.exponentialRampToValueAtTime(42, now + 0.18 * tune.decay)
    g.gain.setValueAtTime(0.7, now)
    g.gain.exponentialRampToValueAtTime(0.001, now + 0.22 * tune.decay)
    osc.connect(g)
    g.connect(master)
    osc.start(now)
    osc.stop(now + 0.24 * tune.decay)

    const noise = ctx.createBufferSource()
    noise.buffer = createNoiseBuffer(ctx, 0.22)
    const f = ctx.createBiquadFilter()
    f.type = 'bandpass'
    f.frequency.value = tune.filterFreq
    const nG = ctx.createGain()
    nG.gain.setValueAtTime(tune.grit, now)
    nG.gain.exponentialRampToValueAtTime(0.001, now + 0.18)
    noise.connect(f)
    f.connect(nG)
    nG.connect(master)
    noise.start(now)
  } else if (key === 'door') {
    pulseColor = '#c084fc'
    const latch = ctx.createOscillator()
    const lG = ctx.createGain()
    latch.type = 'square'
    latch.frequency.setValueAtTime(520 * tune.pitch, now)
    latch.frequency.exponentialRampToValueAtTime(180, now + 0.06)
    lG.gain.setValueAtTime(0.22, now)
    lG.gain.exponentialRampToValueAtTime(0.001, now + 0.07)
    latch.connect(lG)
    lG.connect(master)
    latch.start(now)
    latch.stop(now + 0.08)

    const creak = ctx.createOscillator()
    const cG = ctx.createGain()
    const lp = ctx.createBiquadFilter()
    lp.type = 'lowpass'
    lp.frequency.value = Math.min(1800, tune.filterFreq)
    creak.type = 'sawtooth'
    creak.frequency.setValueAtTime(190 * tune.pitch, now + 0.06)
    creak.frequency.linearRampToValueAtTime(290 * tune.pitch, now + 0.35)
    cG.gain.setValueAtTime(0.001, now + 0.06)
    cG.gain.linearRampToValueAtTime(0.16, now + 0.16)
    cG.gain.exponentialRampToValueAtTime(0.001, now + 0.55)
    creak.connect(lp)
    lp.connect(cG)
    cG.connect(master)
    creak.start(now + 0.06)
    creak.stop(now + 0.58)
  } else if (key === 'rain') {
    pulseColor = '#38bdf8'
    const noise = ctx.createBufferSource()
    noise.buffer = createNoiseBuffer(ctx, 0.7)
    const bp = ctx.createBiquadFilter()
    bp.type = 'bandpass'
    bp.frequency.setValueAtTime(tune.filterFreq * 1.15, now)
    bp.frequency.exponentialRampToValueAtTime(tune.filterFreq * 0.65, now + 0.55)
    bp.Q.value = 0.85
    const rG = ctx.createGain()
    rG.gain.setValueAtTime(0.01, now)
    rG.gain.linearRampToValueAtTime(0.32, now + 0.08)
    rG.gain.exponentialRampToValueAtTime(0.001, now + 0.65)
    noise.connect(bp)
    bp.connect(rG)
    rG.connect(master)
    noise.start(now)
  } else if (key === 'car') {
    pulseColor = '#34d399'
    const eng = ctx.createOscillator()
    const lp = ctx.createBiquadFilter()
    const eG = ctx.createGain()
    eng.type = 'sawtooth'
    eng.frequency.setValueAtTime(52 * tune.pitch, now)
    eng.frequency.exponentialRampToValueAtTime(118 * tune.pitch, now + 0.28)
    eng.frequency.exponentialRampToValueAtTime(60 * tune.pitch, now + 0.62)
    lp.type = 'lowpass'
    lp.frequency.value = 340
    eG.gain.setValueAtTime(0.01, now)
    eG.gain.linearRampToValueAtTime(0.34, now + 0.14)
    eG.gain.exponentialRampToValueAtTime(0.001, now + 0.65)
    eng.connect(lp)
    lp.connect(eG)
    eG.connect(master)
    eng.start(now)
    eng.stop(now + 0.68)
  } else if (key === 'slam') {
    pulseColor = '#fbbf24'
    const sub = ctx.createOscillator()
    const sG = ctx.createGain()
    sub.type = 'triangle'
    sub.frequency.setValueAtTime(140 * tune.pitch, now)
    sub.frequency.exponentialRampToValueAtTime(34, now + 0.25 * tune.decay)
    sG.gain.setValueAtTime(0.62, now)
    sG.gain.exponentialRampToValueAtTime(0.001, now + 0.3 * tune.decay)
    sub.connect(sG)
    sG.connect(master)
    sub.start(now)
    sub.stop(now + 0.32 * tune.decay)

    const burst = ctx.createBufferSource()
    burst.buffer = createNoiseBuffer(ctx, 0.24)
    const bp = ctx.createBiquadFilter()
    bp.type = 'lowpass'
    bp.frequency.value = tune.filterFreq
    const bG = ctx.createGain()
    bG.gain.setValueAtTime(0.32, now)
    bG.gain.exponentialRampToValueAtTime(0.001, now + 0.22)
    burst.connect(bp)
    bp.connect(bG)
    bG.connect(master)
    burst.start(now)
  } else {
    // Footstep tuned by surface
    pulseColor = '#a78bfa'
    const osc = ctx.createOscillator()
    const oG = ctx.createGain()
    osc.type = 'triangle'
    osc.frequency.setValueAtTime(135 * tune.pitch, now)
    osc.frequency.exponentialRampToValueAtTime(46 * tune.pitch, now + 0.09)
    oG.gain.setValueAtTime(surface === 'grass' ? 0.24 : 0.48, now)
    oG.gain.exponentialRampToValueAtTime(0.001, now + 0.12 * tune.decay)
    osc.connect(oG)
    oG.connect(master)
    osc.start(now)
    osc.stop(now + 0.14 * tune.decay)

    const noise = ctx.createBufferSource()
    noise.buffer = createNoiseBuffer(ctx, 0.14)
    const bp = ctx.createBiquadFilter()
    bp.type = 'bandpass'
    bp.frequency.value = tune.filterFreq
    bp.Q.value = surface === 'wet' ? 1.8 : 1.0
    const nG = ctx.createGain()
    nG.gain.setValueAtTime(tune.grit, now)
    nG.gain.exponentialRampToValueAtTime(0.001, now + 0.12 * tune.decay)
    noise.connect(bp)
    bp.connect(nG)
    nG.connect(master)
    noise.start(now)
  }

  dispatchSonicPulse(pulseColor, 1.0)
  return { pulseColor }
}
