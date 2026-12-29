/**
 * Timeline geometry, formatting, track/clip factories, and undo helpers for Edit Studio.
 */

export const TRACK_COLORS = ['blue', 'purple', 'emerald', 'amber', 'cyan']

export function formatTimecode(seconds) {
  const safe = Math.max(0, Number(seconds) || 0)
  const mins = Math.floor(safe / 60)
  const secs = Math.floor(safe % 60)
  const tenths = Math.floor((safe % 1) * 10)
  const mm = mins < 10 ? `0${mins}` : `${mins}`
  const ss = secs < 10 ? `0${secs}` : `${secs}`
  return `${mm}:${ss}.${tenths}`
}

export function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '—'
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function getClipDuration(clip) {
  if (!clip) return 0
  const src = Number(clip.sourceDuration || 0)
  const trimStart = Number(clip.trimStart || 0)
  const trimEnd = clip.trimEnd != null ? Number(clip.trimEnd) : src
  return Math.max(0.1, Number((trimEnd - trimStart).toFixed(2)))
}

export function getTimelineDuration(tracks, mediaDuration = 8) {
  let maxEnd = Math.max(8, Number(mediaDuration) || 8)
  for (const track of tracks || []) {
    for (const clip of track.clips || []) {
      const end = Number(clip.startTime || 0) + getClipDuration(clip)
      if (end > maxEnd) maxEnd = end
    }
  }
  return Math.ceil(maxEnd + 2)
}

export function findFirstSelectedClip(tracks) {
  // Prefer Foley clip first, then SFX/Ambience, then Original audio
  const priority = ['foley', 'sfx', 'ambience', 'custom', 'original']
  for (const kind of priority) {
    const track = (tracks || []).find((t) => t.kind === kind && (t.clips || []).length > 0)
    if (track) {
      return { trackId: track.id, clipId: track.clips[0].id }
    }
  }
  for (const track of tracks || []) {
    if ((track.clips || []).length > 0) {
      return { trackId: track.id, clipId: track.clips[0].id }
    }
  }
  return { trackId: (tracks || [])[0]?.id || null, clipId: null }
}

export function createClipFromLibraryItem(item, startTime = 0, color = 'amber') {
  const dur = Math.max(0.2, Number(item.duration || 2.0))
  return {
    id: `clip-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    name: item.name || item.filename || 'Sound Effect',
    filename: item.filename || item.name || 'sfx.wav',
    audioUrl: item.audio_url || '',
    sourceDuration: dur,
    startTime: Math.max(0, Number(startTime.toFixed(2))),
    trimStart: 0,
    trimEnd: dur,
    volume: 90,
    fadeIn: false,
    fadeOut: false,
    fadeInDuration: 0.4,
    fadeOutDuration: 0.4,
    normalize: false,
    muted: false,
    peaks: Array.isArray(item.peaks) ? item.peaks : [],
    foleyPrompt: item.category ? `${item.category}: ${item.name}` : 'Custom audio asset',
    detectedAction: item.category || 'Sound Effect',
    color,
  }
}

export function buildRulerTicks(totalSeconds, pixelsPerSec) {
  let step = 1
  if (pixelsPerSec < 28) step = 5
  else if (pixelsPerSec < 50) step = 2
  else if (pixelsPerSec > 130) step = 0.5

  const ticks = []
  const limit = Math.max(10, Math.ceil(totalSeconds))
  for (let t = 0; t <= limit + 0.001; t += step) {
    const rounded = Number(t.toFixed(1))
    const isMajor = step >= 1 ? rounded % (step * 2) === 0 || step === 1 : rounded % 1 === 0
    ticks.push({
      time: rounded,
      left: rounded * pixelsPerSec,
      major: isMajor,
      label: Number.isInteger(rounded) ? `${rounded}s` : `${rounded.toFixed(1)}s`,
    })
  }
  return ticks
}

export function cloneTracks(tracks) {
  return JSON.parse(JSON.stringify(tracks || []))
}

export function cloneStudioDoc(doc) {
  return {
    title: doc.title || 'Untitled Project',
    tracks: cloneTracks(doc.tracks),
    masterSettings: { ...(doc.masterSettings || { masterVolume: 100, playbackSpeed: 1, zoom: 100 }) },
  }
}
