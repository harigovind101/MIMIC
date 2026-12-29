/**
 * Synchronized Web Audio multitrack mixer for real-time Edit Studio playback
 * and Sound Effects Library auditioning.
 */

let audioCtx = null
const bufferCache = new Map()
const inFlightDecodes = new Map()

let activeNodes = []
let activePlaySession = 0

let previewSource = null
let previewGain = null

function getAudioContext() {
  const Ctx = window.AudioContext || window.webkitAudioContext
  if (!Ctx) return null
  if (!audioCtx) {
    audioCtx = new Ctx()
  }
  if (audioCtx.state === 'suspended') {
    audioCtx.resume().catch(() => {})
  }
  return audioCtx
}

export function resolveMediaUrl(apiBase, url) {
  if (!url) return ''
  if (
    url.startsWith('http://') ||
    url.startsWith('https://') ||
    url.startsWith('blob:') ||
    url.startsWith('data:')
  ) {
    return url
  }
  const base = (apiBase || 'http://127.0.0.1:8000').replace(/\/$/, '')
  return `${base}${url.startsWith('/') ? '' : '/'}${url}`
}

export async function decodeAudioUrl(apiBase, url, authToken = '') {
  const resolved = resolveMediaUrl(apiBase, url)
  if (!resolved) return null
  if (bufferCache.has(resolved)) {
    return bufferCache.get(resolved)
  }
  if (inFlightDecodes.has(resolved)) {
    return inFlightDecodes.get(resolved)
  }

  const ctx = getAudioContext()
  if (!ctx) return null

  const task = (async () => {
    try {
      const headers =
        authToken && !resolved.startsWith('blob:')
          ? { Authorization: `Bearer ${authToken}` }
          : undefined
      const res = await fetch(resolved, headers ? { headers } : undefined)
      if (!res.ok) return null
      const arrayBuf = await res.arrayBuffer()
      const decoded = await ctx.decodeAudioData(arrayBuf.slice(0))
      bufferCache.set(resolved, decoded)
      return decoded
    } catch {
      return null
    } finally {
      inFlightDecodes.delete(resolved)
    }
  })()

  inFlightDecodes.set(resolved, task)
  return task
}

export function preloadStudioAudio(apiBase, tracks, authToken = '') {
  const urls = new Set()
  for (const track of tracks || []) {
    for (const clip of track.clips || []) {
      if (clip.audioUrl) urls.add(clip.audioUrl)
    }
  }
  return Promise.all([...urls].map((u) => decodeAudioUrl(apiBase, u, authToken)))
}

function measureBufferSegmentPeak(buffer, trimStart, trimEnd) {
  if (!buffer) return 1
  const sr = buffer.sampleRate || 48000
  const startSample = Math.max(0, Math.floor(trimStart * sr))
  const endSample = Math.min(buffer.length, Math.ceil((trimEnd || buffer.duration) * sr))
  if (endSample <= startSample) return 1

  const step = Math.max(1, Math.floor((endSample - startSample) / 16000))
  let maxPeak = 0
  for (let ch = 0; ch < buffer.numberOfChannels; ch += 1) {
    const data = buffer.getChannelData(ch)
    for (let i = startSample; i < endSample; i += step) {
      const val = Math.abs(data[i])
      if (val > maxPeak) maxPeak = val
    }
  }
  return maxPeak
}

function scheduleClipBuffer(ctx, masterGain, buffer, clip, track, playheadTime, playbackSpeed, sessionId) {
  if (sessionId !== activePlaySession || !buffer) return

  const clipStart = Math.max(0, Number(clip.startTime || 0))
  const srcDuration = Number(clip.sourceDuration || buffer.duration || 0)
  const trimStart = Math.max(0, Math.min(srcDuration, Number(clip.trimStart || 0)))
  const rawTrimEnd = clip.trimEnd != null ? Number(clip.trimEnd) : srcDuration
  const trimEnd = Math.max(trimStart + 0.05, Math.min(buffer.duration || srcDuration, rawTrimEnd))
  const clipDuration = Math.max(0.05, trimEnd - trimStart)
  const clipEnd = clipStart + clipDuration

  if (playheadTime >= clipEnd - 0.01) return

  const trackVol = Math.max(0, Number(track.volume ?? 100) / 100)
  const clipVol = Math.max(0, Number(clip.volume ?? 100) / 100)
  let normGain = 1
  if (clip.normalize) {
    const segPeak = measureBufferSegmentPeak(buffer, trimStart, trimEnd)
    if (segPeak > 0.005) {
      normGain = Math.min(3.5, 0.92 / segPeak)
    }
  }

  const targetGain = Math.min(3.0, Math.max(0.0001, trackVol * clipVol * normGain))
  const speed = Math.max(0.25, Number(playbackSpeed || 1))

  const elapsedInClip = Math.max(0, playheadTime - clipStart)
  const delayCtx = playheadTime < clipStart ? (clipStart - playheadTime) / speed : 0
  const bufferOffset = trimStart + elapsedInClip
  const remainingClipSec = Math.max(0.02, clipDuration - elapsedInClip)
  const realDurationSec = remainingClipSec / speed

  const now = ctx.currentTime + 0.015
  const startAt = now + delayCtx
  const endAt = startAt + realDurationSec

  const gainNode = ctx.createGain()
  const fadeInDur = clip.fadeIn ? Math.min(clipDuration * 0.45, Number(clip.fadeInDuration || 0.6)) : 0
  const fadeOutDur = clip.fadeOut ? Math.min(clipDuration * 0.45, Number(clip.fadeOutDuration || 0.6)) : 0

  let initialGain = targetGain
  if (fadeInDur > 0 && elapsedInClip < fadeInDur) {
    initialGain = Math.max(0.0001, targetGain * (elapsedInClip / fadeInDur))
  }
  if (fadeOutDur > 0 && clipDuration - elapsedInClip < fadeOutDur) {
    const remOut = Math.max(0, clipDuration - elapsedInClip)
    initialGain = Math.min(initialGain, Math.max(0.0001, targetGain * (remOut / fadeOutDur)))
  }

  gainNode.gain.setValueAtTime(initialGain, startAt)

  if (fadeInDur > 0 && elapsedInClip < fadeInDur) {
    const fadeInEndCtx = startAt + (fadeInDur - elapsedInClip) / speed
    gainNode.gain.linearRampToValueAtTime(targetGain, Math.min(endAt, fadeInEndCtx))
  }

  if (fadeOutDur > 0) {
    const fadeOutStartOffset = Math.max(0, clipDuration - fadeOutDur)
    const fadeOutStartCtx =
      elapsedInClip < fadeOutStartOffset
        ? startAt + (fadeOutStartOffset - elapsedInClip) / speed
        : startAt
    if (fadeOutStartCtx > startAt && fadeOutStartCtx < endAt) {
      gainNode.gain.setValueAtTime(targetGain, fadeOutStartCtx)
    }
    gainNode.gain.linearRampToValueAtTime(0.0001, endAt)
  }

  const srcNode = ctx.createBufferSource()
  srcNode.buffer = buffer
  srcNode.playbackRate.value = speed
  srcNode.connect(gainNode)
  gainNode.connect(masterGain)

  srcNode.start(startAt, bufferOffset)
  srcNode.stop(endAt + 0.01)

  activeNodes.push({ srcNode, gainNode })
}

export function stopStudioMix() {
  activePlaySession += 1
  for (const node of activeNodes) {
    try {
      node.srcNode.stop()
    } catch {
      // Ignore already-stopped nodes
    }
    try {
      node.srcNode.disconnect()
      node.gainNode.disconnect()
    } catch {
      // Ignore disconnect errors
    }
  }
  activeNodes = []
}

export function startStudioMix({
  apiBase,
  playheadTime = 0,
  tracks = [],
  masterVolume = 100,
  playbackSpeed = 1,
  authToken = '',
}) {
  stopStudioMix()
  const ctx = getAudioContext()
  if (!ctx) return false

  const sessionId = activePlaySession
  const masterGain = ctx.createGain()
  masterGain.gain.setValueAtTime(Math.max(0, Math.min(1.5, Number(masterVolume) / 100)), ctx.currentTime)
  masterGain.connect(ctx.destination)

  let scheduledAny = false
  const startedAtPerf = performance.now()

  for (const track of tracks) {
    if (track.muted || track.visible === false) continue
    for (const clip of track.clips || []) {
      if (clip.muted || !clip.audioUrl) continue
      scheduledAny = true
      const resolved = resolveMediaUrl(apiBase, clip.audioUrl)
      const cached = bufferCache.get(resolved)
      if (cached) {
        scheduleClipBuffer(ctx, masterGain, cached, clip, track, playheadTime, playbackSpeed, sessionId)
      } else {
        decodeAudioUrl(apiBase, clip.audioUrl, authToken).then((decoded) => {
          if (!decoded || sessionId !== activePlaySession) return
          const driftSec = ((performance.now() - startedAtPerf) / 1000) * playbackSpeed
          scheduleClipBuffer(
            ctx,
            masterGain,
            decoded,
            clip,
            track,
            playheadTime + driftSec,
            playbackSpeed,
            sessionId
          )
        })
      }
    }
  }

  return scheduledAny
}

export function stopSoundLibraryPreview() {
  if (previewSource) {
    try {
      previewSource.stop()
      previewSource.disconnect()
    } catch {
      // Ignore stop error
    }
    previewSource = null
  }
  if (previewGain) {
    try {
      previewGain.disconnect()
    } catch {
      // Ignore
    }
    previewGain = null
  }
}

export async function playSoundLibraryPreview(apiBase, audioUrl, volume = 0.85, onEnded = null, authToken = '') {
  stopSoundLibraryPreview()
  const ctx = getAudioContext()
  if (!ctx || !audioUrl) return null

  const buffer = await decodeAudioUrl(apiBase, audioUrl, authToken)
  if (!buffer) return null

  const gain = ctx.createGain()
  gain.gain.setValueAtTime(Math.max(0.05, Math.min(1.5, volume)), ctx.currentTime)
  gain.connect(ctx.destination)

  const src = ctx.createBufferSource()
  src.buffer = buffer
  src.connect(gain)
  src.onended = () => {
    if (previewSource === src) {
      previewSource = null
      previewGain = null
    }
    if (onEnded) onEnded()
  }

  previewSource = src
  previewGain = gain
  src.start()
  return { duration: buffer.duration }
}
