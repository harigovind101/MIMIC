import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import AppShell from '../components/AppShell'
import ProjectThumb from '../components/ProjectThumb'
import SoundWaveform from '../components/SoundWaveform'
import { IndeterminateBar } from '../components/ui/Primitives'
import {
  IconArrowLeft,
  IconCheck,
  IconChevronDown,
  IconChevronRight,
  IconClose,
  IconDownload,
  IconEdit,
  IconEye,
  IconFilm,
  IconMaximize,
  IconMusic,
  IconMute,
  IconPause,
  IconPlay,
  IconPlus,
  IconRedo,
  IconRefresh,
  IconSave,
  IconSearch,
  IconSkipBack,
  IconSkipForward,
  IconSliders,
  IconStop,
  IconTrash,
  IconUndo,
  IconUploadCloud,
  IconVolume,
  IconWaveform,
  IconZoomIn,
  IconZoomOut,
} from '../components/Icons'
import { useApp } from '../context/useApp'
import { startFoleyLoop, stopFoleyLoop } from '../utils/soundSynth'
import {
  playSoundLibraryPreview,
  preloadStudioAudio,
  resolveMediaUrl,
  startStudioMix,
  stopSoundLibraryPreview,
  stopStudioMix,
} from '../utils/studioAudioEngine'
import {
  TRACK_COLORS,
  buildRulerTicks,
  cloneStudioDoc,
  createClipFromLibraryItem,
  findFirstSelectedClip,
  formatBytes,
  formatTimecode,
  getClipDuration,
  getTimelineDuration,
} from '../utils/studioHelpers'
import './Studio.css'

function renderTrackBadgeIcon(kind) {
  if (kind === 'foley') return <IconWaveform size={13} />
  if (kind === 'ambience') return <IconMusic size={13} />
  if (kind === 'sfx') return <IconSliders size={13} />
  return <IconVolume size={13} />
}

export default function Studio() {
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const { projects, settings, showToast, refreshProjects, getAuthToken } = useApp()

  const apiBase = useMemo(
    () => (settings?.apiUrl || 'http://127.0.0.1:8000').replace(/\/$/, ''),
    [settings?.apiUrl]
  )

  const previewCardRef = useRef(null)
  const videoRef = useRef(null)
  const audioUploadInputRef = useRef(null)
  const timelineScrollRef = useRef(null)

  // Loaded backend studio project & assets
  const [loadingProject, setLoadingProject] = useState(true)
  const [projectError, setProjectError] = useState('')
  const [studioProject, setStudioProject] = useState(null)
  const [soundCategories, setSoundCategories] = useState([])
  const [exportsList, setExportsList] = useState([])

  // Undo / Redo Document State
  const [docHistory, setDocHistory] = useState({
    past: [],
    present: {
      title: 'Untitled Foley Project',
      tracks: [],
      masterSettings: { masterVolume: 100, playbackSpeed: 1, zoom: 100 },
    },
    future: [],
  })
  const docPresentRef = useRef(docHistory.present)

  // Selection, Save, Preview & Transport State
  const [selectedTrackId, setSelectedTrackId] = useState(null)
  const [selectedClipId, setSelectedClipId] = useState(null)
  const [saveStatus, setSaveStatus] = useState('saved') // 'saved' | 'dirty' | 'saving'
  const [lastSavedText, setLastSavedText] = useState('Saved just now')

  const [isPlaying, setIsPlaying] = useState(false)
  const [playheadTime, setPlayheadTime] = useState(0)
  const playheadRef = useRef(0)

  useEffect(() => {
    docPresentRef.current = docHistory.present
    playheadRef.current = playheadTime
  }, [docHistory.present, playheadTime])
  const [videoDuration, setVideoDuration] = useState(8)

  const [editingTitle, setEditingTitle] = useState(false)
  const [titleDraft, setTitleDraft] = useState('')

  // Sound Library UI state
  const [libraryCollapsed, setLibraryCollapsed] = useState(false)
  const [librarySearch, setLibrarySearch] = useState('')
  const [openCategories, setOpenCategories] = useState({})
  const [previewingSound, setPreviewingSound] = useState(null)
  const [uploadingAudio, setUploadingAudio] = useState(false)

  // FFmpeg Preview & Export UI state
  const [previewRendering, setPreviewRendering] = useState(false)
  const [renderedPreviewUrl, setRenderedPreviewUrl] = useState('')
  const [previewFresh, setPreviewFresh] = useState(false)

  const [replaceModalOpen, setReplaceModalOpen] = useState(false)
  const [exportModalOpen, setExportModalOpen] = useState(false)
  const [exportState, setExportState] = useState({
    running: false,
    startedAt: null,
    stage: '',
    error: '',
    activeExport: null,
  })
  const [exportNowTs, setExportNowTs] = useState(() => Date.now())
  const exportElapsed =
    exportState.running && exportState.startedAt
      ? Math.max(0, Math.floor((exportNowTs - exportState.startedAt) / 1000))
      : 0

  useEffect(() => {
    if (!exportState.running || !exportState.startedAt) return undefined
    const timer = setInterval(() => {
      setExportNowTs(Date.now())
    }, 500)
    return () => clearInterval(timer)
  }, [exportState.running, exportState.startedAt])

  // Drag state ref for timeline clip move / resize
  const dragRef = useRef(null)
  const sliderSnapshotRef = useRef(null)
  const autoSaveTimerRef = useRef(null)

  const present = docHistory.present
  const { title, tracks, masterSettings } = present
  const zoom = Number(masterSettings?.zoom || 100)
  const masterVolume = Number(masterSettings?.masterVolume ?? 100)
  const playbackSpeed = Number(masterSettings?.playbackSpeed || 1)
  const pixelsPerSec = 46 * (zoom / 100)

  const selectedClip = (() => {
    for (const track of tracks) {
      const match = (track.clips || []).find((c) => c.id === selectedClipId)
      if (match) return { clip: match, track }
    }
    return null
  })()

  const timelineTotalSec = useMemo(
    () => getTimelineDuration(tracks, Math.max(videoDuration, 18)),
    [tracks, videoDuration]
  )

  const playbackDuration = useMemo(() => {
    let maxClipEnd = 0
    for (const t of tracks) {
      for (const c of t.clips || []) {
        const end = Number(c.startTime || 0) + getClipDuration(c)
        if (end > maxClipEnd) maxClipEnd = end
      }
    }
    return Math.max(videoDuration || 0, maxClipEnd || 0, 8)
  }, [tracks, videoDuration])

  const hasAnyRealAudioClips = useMemo(
    () => tracks.some((t) => (t.clips || []).some((c) => Boolean(c.audioUrl))),
    [tracks]
  )

  const activeVideoSrc = previewFresh && renderedPreviewUrl
    ? resolveMediaUrl(apiBase, renderedPreviewUrl)
    : studioProject?.output_video
      ? resolveMediaUrl(apiBase, studioProject.output_video)
      : location.state?.localPreviewUrl || ''

  // Determine target project cleanly from navigation state, query param, or workspace list
  const requestedProjectId = searchParams.get('projectId')
  const bootstrapProjectSeed = useMemo(() => {
    if (location.state && (location.state.id || location.state.title || location.state.output_video)) {
      return location.state
    }
    if (requestedProjectId) {
      const found = projects.find((p) => String(p.id) === String(requestedProjectId))
      if (found) return found
      if (/^\d+$/.test(requestedProjectId)) return { id: Number(requestedProjectId) }
    }
    const dbProj = projects.find((p) => Number.isInteger(Number(p.id)))
    if (dbProj) return dbProj
    return projects[0] || {
      title: 'Walking Scene',
      action: 'Walking on Pavement',
      foley_prompt: 'Footsteps on wet floor',
      theme: 'walking',
    }
  }, [location.state, requestedProjectId, projects])

  const targetResolveKey = useMemo(() => {
    if (Number.isInteger(Number(bootstrapProjectSeed?.id))) {
      return `id:${Number(bootstrapProjectSeed.id)}`
    }
    if (bootstrapProjectSeed?.output_video) {
      return `vid:${bootstrapProjectSeed.output_video}`
    }
    return `title:${bootstrapProjectSeed?.title || 'Walking Scene'}`
  }, [bootstrapProjectSeed])

  // Stop all audio when leaving Studio
  useEffect(() => {
    return () => {
      stopStudioMix()
      stopSoundLibraryPreview()
      stopFoleyLoop()
      if (autoSaveTimerRef.current) clearTimeout(autoSaveTimerRef.current)
    }
  }, [])

  // Load Studio project + Sound Library from PostgreSQL/FastAPI
  useEffect(() => {
    let active = true

    async function loadWorkspace() {
      await Promise.resolve()
      if (!active) return
      const token = getAuthToken()
      if (!token) {
        setLoadingProject(false)
        setProjectError('Authentication required to open Edit Studio.')
        return
      }
      setLoadingProject(true)
      setProjectError('')
      stopStudioMix()
      stopFoleyLoop()
      setIsPlaying(false)
      setPlayheadTime(0)

      try {
        const seedId = Number(bootstrapProjectSeed?.id)
        const payload = {
          project_id: Number.isInteger(seedId) ? seedId : null,
          title: bootstrapProjectSeed?.title || 'Untitled Foley Project',
          action: bootstrapProjectSeed?.action || '',
          foley_prompt: bootstrapProjectSeed?.foley_prompt || '',
          output_video: bootstrapProjectSeed?.output_video || null,
          theme: bootstrapProjectSeed?.theme || 'walking',
        }

        // Reuse an existing DB project with matching title when opening a demo preset repeatedly
        if (!payload.project_id && !payload.output_video) {
          const existingByTitle = projects.find(
            (p) => Number.isInteger(Number(p.id)) && p.title === payload.title
          )
          if (existingByTitle) {
            payload.project_id = Number(existingByTitle.id)
          }
        }

        const [projRes, libRes] = await Promise.all([
          fetch(`${apiBase}/studio/projects/resolve`, {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              Authorization: `Bearer ${token}`,
            },
            body: JSON.stringify(payload),
          }),
          fetch(`${apiBase}/studio/sound-library`, {
            headers: { Authorization: `Bearer ${token}` },
          }),
        ])

        const projData = await projRes.json()
        if (!projRes.ok || !projData?.ok) {
          throw new Error(projData?.detail || 'Could not load Studio project.')
        }

        const libData = libRes.ok ? await libRes.json() : { categories: [] }
        if (!active) return

        const loadedProj = projData.project
        const loadedTracks = Array.isArray(projData.tracks) ? projData.tracks : []
        const loadedMaster = projData.master_settings || {
          masterVolume: 100,
          playbackSpeed: 1,
          zoom: 100,
        }

        setStudioProject(loadedProj)
        setExportsList(Array.isArray(projData.exports) ? projData.exports : [])
        setRenderedPreviewUrl(projData.last_preview_url || '')
        setPreviewFresh(false)
        setVideoDuration(Math.max(Number(loadedProj?.duration || 8), 8))

        setDocHistory({
          past: [],
          present: {
            title: loadedProj?.title || payload.title,
            tracks: loadedTracks,
            masterSettings: loadedMaster,
          },
          future: [],
        })
        setSaveStatus('saved')
        setLastSavedText(projData.updated_at ? 'Restored saved state' : 'Saved just now')

        const firstSel = findFirstSelectedClip(loadedTracks)
        setSelectedTrackId(firstSel.trackId)
        setSelectedClipId(firstSel.clipId)

        const cats = Array.isArray(libData?.categories) ? libData.categories : []
        setSoundCategories(cats)
        const firstPopulated = cats.find((c) => c.items && c.items.length > 0)
        if (firstPopulated) {
          setOpenCategories({ [firstPopulated.name]: true })
        }

        preloadStudioAudio(apiBase, loadedTracks, token).catch(() => {})
        if (!payload.project_id && loadedProj?.id) {
          refreshProjects()
        }
      } catch (err) {
        if (active) {
          setProjectError(err?.message || 'Failed to load Edit Studio workspace.')
        }
      } finally {
        if (active) setLoadingProject(false)
      }
    }

    loadWorkspace()
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiBase, targetResolveKey])

  // Commit state change onto Undo stack
  const commitDocChange = useCallback((updater, summaryLabel = '') => {
    setDocHistory((prev) => {
      const nextPresent =
        typeof updater === 'function' ? updater(cloneStudioDoc(prev.present)) : updater
      const past = [...prev.past.slice(-39), cloneStudioDoc(prev.present)]
      return { past, present: nextPresent, future: [] }
    })
    setSaveStatus('dirty')
    setPreviewFresh(false)
    if (summaryLabel) {
      setLastSavedText('Unsaved changes')
    } else {
      setLastSavedText('Unsaved changes')
    }
  }, [])

  // Live update without pushing Undo frames (used while actively dragging sliders/clips)
  const updateDocLive = useCallback((updater) => {
    setDocHistory((prev) => {
      const nextPresent =
        typeof updater === 'function' ? updater(cloneStudioDoc(prev.present)) : updater
      return { ...prev, present: nextPresent }
    })
    setSaveStatus('dirty')
    setPreviewFresh(false)
    setLastSavedText('Unsaved changes')
  }, [])

  const handleUndo = useCallback(() => {
    setDocHistory((prev) => {
      if (prev.past.length === 0) return prev
      const previous = prev.past[prev.past.length - 1]
      const newPast = prev.past.slice(0, -1)
      return {
        past: newPast,
        present: previous,
        future: [cloneStudioDoc(prev.present), ...prev.future].slice(0, 40),
      }
    })
    setSaveStatus('dirty')
    setPreviewFresh(false)
    setLastSavedText('Unsaved changes')
  }, [])

  const handleRedo = useCallback(() => {
    setDocHistory((prev) => {
      if (prev.future.length === 0) return prev
      const next = prev.future[0]
      const newFuture = prev.future.slice(1)
      return {
        past: [...prev.past, cloneStudioDoc(prev.present)].slice(-40),
        present: next,
        future: newFuture,
      }
    })
    setSaveStatus('dirty')
    setPreviewFresh(false)
    setLastSavedText('Unsaved changes')
  }, [])

  // Save current edit state to PostgreSQL
  const handleSaveProject = useCallback(
    async (silent = false, summary = 'Saved Studio edit state') => {
      if (!studioProject?.id) return false
      const token = getAuthToken()
      if (!token) return false

      const snap = docPresentRef.current
      setSaveStatus('saving')
      try {
        const res = await fetch(`${apiBase}/studio/projects/${studioProject.id}/state`, {
          method: 'PUT',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            title: snap.title,
            tracks: snap.tracks,
            master_settings: snap.masterSettings,
            summary,
          }),
        })
        const data = await res.json()
        if (!res.ok || !data?.ok) {
          throw new Error(data?.detail || 'Save failed')
        }
        setSaveStatus('saved')
        setLastSavedText('Saved just now')
        refreshProjects()
        if (!silent) {
          showToast('Project edits saved to PostgreSQL.', 'success')
        }
        return true
      } catch (err) {
        setSaveStatus('dirty')
        setLastSavedText('Save error')
        if (!silent) {
          showToast(err?.message || 'Could not save edits.', 'error')
        }
        return false
      }
    },
    [apiBase, getAuthToken, refreshProjects, showToast, studioProject]
  )

  // Debounced Auto-Save (3s after unsaved edits stop)
  useEffect(() => {
    if (saveStatus !== 'dirty' || !studioProject?.id || dragRef.current) return undefined
    if (autoSaveTimerRef.current) clearTimeout(autoSaveTimerRef.current)
    autoSaveTimerRef.current = setTimeout(() => {
      handleSaveProject(true, 'Auto-saved timeline state')
    }, 3000)
    return () => {
      if (autoSaveTimerRef.current) clearTimeout(autoSaveTimerRef.current)
    }
  }, [saveStatus, docHistory.present, studioProject?.id, handleSaveProject])

  // Switch project via Top Bar selector
  function handleSwitchProject(newId) {
    if (!newId) return
    navigate(`/studio?projectId=${newId}`)
  }

  // Title editing handlers
  function startEditingTitle() {
    setTitleDraft(title)
    setEditingTitle(true)
  }

  function finishEditingTitle() {
    setEditingTitle(false)
    const trimmed = titleDraft.trim()
    if (trimmed && trimmed !== title) {
      commitDocChange((doc) => ({ ...doc, title: trimmed }), 'Renamed project')
    }
  }

  // Start / Stop synchronized audio + video transport
  const startPlaybackEngine = useCallback(
    (fromTime) => {
      stopSoundLibraryPreview()
      setPreviewingSound(null)

      const startAt = Math.max(0, Math.min(playbackDuration, fromTime))
      const token = getAuthToken()
      const video = videoRef.current
      const usingRenderedPreview = Boolean(previewFresh && renderedPreviewUrl)

      if (video && activeVideoSrc) {
        const videoLen = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : videoDuration
        if (Math.abs(video.currentTime - Math.min(startAt, videoLen)) > 0.12) {
          video.currentTime = Math.min(startAt, Math.max(0, videoLen - 0.05))
        }
        video.playbackRate = playbackSpeed
        // Mute video only when driving independent stems via Web Audio API cleanly
        if (usingRenderedPreview || !hasAnyRealAudioClips) {
          video.muted = false
          video.volume = Math.max(0, Math.min(1, masterVolume / 100))
        } else {
          video.muted = true
        }
        if (startAt < videoLen) {
          video.play().catch(() => {})
        }
      }

      if (!usingRenderedPreview) {
        if (hasAnyRealAudioClips) {
          startStudioMix({
            apiBase,
            playheadTime: startAt,
            tracks,
            masterVolume,
            playbackSpeed,
            authToken: token,
          })
        } else if (!studioProject?.has_real_video) {
          const foleyTrack = tracks.find((t) => t.kind === 'foley')
          if (foleyTrack && !foleyTrack.muted && foleyTrack.visible !== false) {
            const gain = ((foleyTrack.volume ?? 100) / 100) * (masterVolume / 100)
            startFoleyLoop(studioProject?.theme || 'walking', { volume: gain })
          }
        }
      }
    },
    [
      activeVideoSrc,
      apiBase,
      getAuthToken,
      hasAnyRealAudioClips,
      masterVolume,
      playbackDuration,
      playbackSpeed,
      previewFresh,
      renderedPreviewUrl,
      studioProject?.has_real_video,
      studioProject?.theme,
      tracks,
      videoDuration,
    ]
  )

  const pausePlaybackEngine = useCallback(() => {
    setIsPlaying(false)
    stopStudioMix()
    stopFoleyLoop()
    if (videoRef.current) {
      videoRef.current.pause()
    }
  }, [])

  const togglePlayPause = useCallback(() => {
    if (isPlaying) {
      pausePlaybackEngine()
    } else {
      const startFrom = playheadRef.current >= playbackDuration - 0.08 ? 0 : playheadRef.current
      if (startFrom === 0) setPlayheadTime(0)
      setIsPlaying(true)
      startPlaybackEngine(startFrom)
    }
  }, [isPlaying, pausePlaybackEngine, playbackDuration, startPlaybackEngine])

  const stopPlayback = useCallback(() => {
    pausePlaybackEngine()
    setPlayheadTime(0)
    if (videoRef.current) {
      videoRef.current.currentTime = 0
    }
  }, [pausePlaybackEngine])

  const seekToTime = useCallback(
    (nextSec) => {
      const clamped = Math.max(0, Math.min(playbackDuration, Number(nextSec) || 0))
      setPlayheadTime(clamped)
      if (videoRef.current && activeVideoSrc) {
        const videoLen =
          Number.isFinite(videoRef.current.duration) && videoRef.current.duration > 0
            ? videoRef.current.duration
            : videoDuration
        videoRef.current.currentTime = Math.min(clamped, Math.max(0, videoLen - 0.03))
      }
      if (isPlaying) {
        startPlaybackEngine(clamped)
      }
    },
    [activeVideoSrc, isPlaying, playbackDuration, startPlaybackEngine, videoDuration]
  )

  const stepFrame = useCallback(
    (dir) => {
      pausePlaybackEngine()
      const fps = Number(studioProject?.fps || 25)
      const frameSec = 1 / Math.max(10, fps)
      seekToTime(+(playheadRef.current + dir * frameSec).toFixed(3))
    },
    [pausePlaybackEngine, seekToTime, studioProject?.fps]
  )

  // Live animation loop keeping playhead & video frame synced
  useEffect(() => {
    if (!isPlaying) return undefined
    let rafId = 0
    let lastPerf = performance.now()

    function tick(now) {
      const dt = Math.min(0.1, (now - lastPerf) / 1000) * playbackSpeed
      lastPerf = now

      const video = videoRef.current
      let nextTime = playheadRef.current + dt
      if (video && activeVideoSrc && !video.paused && !video.ended) {
        nextTime = video.currentTime
      }

      if (nextTime >= playbackDuration) {
        setPlayheadTime(playbackDuration)
        setIsPlaying(false)
        stopStudioMix()
        stopFoleyLoop()
        if (video) video.pause()
        return
      }

      setPlayheadTime(nextTime)
      rafId = requestAnimationFrame(tick)
    }

    rafId = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(rafId)
  }, [isPlaying, activeVideoSrc, playbackDuration, playbackSpeed])

  // Restart Web Audio stems live if user tweaks volume / mute / fades during playback
  const mixSignature = useMemo(
    () =>
      JSON.stringify({
        masterVolume,
        playbackSpeed,
        tracks: tracks.map((t) => ({
          id: t.id,
          v: t.volume,
          m: t.muted,
          vis: t.visible,
          clips: (t.clips || []).map((c) => ({
            id: c.id,
            u: c.audioUrl,
            s: c.startTime,
            ts: c.trimStart,
            te: c.trimEnd,
            v: c.volume,
            m: c.muted,
            fi: c.fadeIn,
            fo: c.fadeOut,
            fid: c.fadeInDuration,
            fod: c.fadeOutDuration,
            n: c.normalize,
          })),
        })),
      }),
    [masterVolume, playbackSpeed, tracks]
  )

  useEffect(() => {
    if (!isPlaying || (previewFresh && renderedPreviewUrl)) return
    startPlaybackEngine(playheadRef.current)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mixSignature])

  // Keyboard shortcuts: Space (Play/Pause), Ctrl+Z (Undo), Ctrl+Shift+Z/Ctrl+Y (Redo), Ctrl+S (Save)
  useEffect(() => {
    function onKeyDown(e) {
      const tag = document.activeElement?.tagName?.toLowerCase()
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return

      if (e.code === 'Space') {
        e.preventDefault()
        togglePlayPause()
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault()
        if (e.shiftKey) handleRedo()
        else handleUndo()
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
        e.preventDefault()
        handleRedo()
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault()
        handleSaveProject(false, 'Saved Studio edits (shortcut)')
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [handleRedo, handleSaveProject, handleUndo, togglePlayPause])

  // Pointer Drag & Resize Handlers on Window
  useEffect(() => {
    function onPointerMove(e) {
      const drag = dragRef.current
      if (!drag) return
      const deltaPx = e.clientX - drag.startX
      const deltaSec = deltaPx / drag.pixelsPerSec

      updateDocLive((doc) => {
        const nextTracks = doc.tracks.map((track) => {
          if (track.id !== drag.trackId) return track
          return {
            ...track,
            clips: (track.clips || []).map((clip) => {
              if (clip.id !== drag.clipId) return clip
              if (drag.mode === 'move') {
                const movedStart = Math.max(0, +(drag.origStartTime + deltaSec).toFixed(2))
                return { ...clip, startTime: movedStart }
              }
              if (drag.mode === 'trim-right') {
                const maxEnd = Math.max(drag.origTrimStart + 0.1, drag.sourceDuration)
                const nextTrimEnd = Math.min(
                  maxEnd,
                  Math.max(drag.origTrimStart + 0.1, +(drag.origTrimEnd + deltaSec).toFixed(2))
                )
                return { ...clip, trimEnd: nextTrimEnd }
              }
              if (drag.mode === 'trim-left') {
                const nextTrimStart = Math.max(
                  0,
                  Math.min(drag.origTrimEnd - 0.1, +(drag.origTrimStart + deltaSec).toFixed(2))
                )
                const shift = nextTrimStart - drag.origTrimStart
                const nextStart = Math.max(0, +(drag.origStartTime + shift).toFixed(2))
                return { ...clip, trimStart: nextTrimStart, startTime: nextStart }
              }
              return clip
            }),
          }
        })
        return { ...doc, tracks: nextTracks }
      })
    }

    function onPointerUp() {
      const drag = dragRef.current
      if (!drag) return
      dragRef.current = null
      const before = JSON.stringify(drag.snapshot)
      const after = JSON.stringify(docPresentRef.current)
      if (before !== after) {
        setDocHistory((prev) => ({
          ...prev,
          past: [...prev.past.slice(-39), drag.snapshot],
          future: [],
        }))
        setSaveStatus('dirty')
        setLastSavedText('Unsaved changes')
      }
    }

    window.addEventListener('pointermove', onPointerMove)
    window.addEventListener('pointerup', onPointerUp)
    return () => {
      window.removeEventListener('pointermove', onPointerMove)
      window.removeEventListener('pointerup', onPointerUp)
    }
  }, [updateDocLive])

  function startClipDrag(e, trackId, clip, mode) {
    if (e.button !== 0) return
    e.stopPropagation()
    setSelectedTrackId(trackId)
    setSelectedClipId(clip.id)

    dragRef.current = {
      mode,
      trackId,
      clipId: clip.id,
      startX: e.clientX,
      pixelsPerSec,
      origStartTime: Number(clip.startTime || 0),
      origTrimStart: Number(clip.trimStart || 0),
      origTrimEnd: Number(clip.trimEnd ?? clip.sourceDuration ?? 2),
      sourceDuration: Math.max(0.2, Number(clip.sourceDuration || 2)),
      snapshot: cloneStudioDoc(docPresentRef.current),
    }
  }

  // Update Helpers for Track & Clip Properties
  function updateTrackProp(trackId, patch, live = false) {
    const fn = live ? updateDocLive : commitDocChange
    fn((doc) => ({
      ...doc,
      tracks: doc.tracks.map((t) => (t.id === trackId ? { ...t, ...patch } : t)),
    }))
  }

  function updateSelectedClip(patch, live = false) {
    if (!selectedClip) return
    const { track, clip } = selectedClip
    const fn = live ? updateDocLive : commitDocChange
    fn((doc) => ({
      ...doc,
      tracks: doc.tracks.map((t) => {
        if (t.id !== track.id) return t
        return {
          ...t,
          clips: (t.clips || []).map((c) => (c.id === clip.id ? { ...c, ...patch } : c)),
        }
      }),
    }))
  }

  function beginSliderHold() {
    if (!sliderSnapshotRef.current) {
      sliderSnapshotRef.current = cloneStudioDoc(docPresentRef.current)
    }
  }

  function endSliderHold() {
    const snap = sliderSnapshotRef.current
    sliderSnapshotRef.current = null
    if (!snap) return
    if (JSON.stringify(snap) !== JSON.stringify(docPresentRef.current)) {
      setDocHistory((prev) => ({
        ...prev,
        past: [...prev.past.slice(-39), snap],
        future: [],
      }))
    }
  }

  function handleAddTrack() {
    const nextIdx = tracks.length
    const color = TRACK_COLORS[nextIdx % TRACK_COLORS.length]
    const newId = `track-custom-${Date.now()}`
    commitDocChange((doc) => ({
      ...doc,
      tracks: [
        ...doc.tracks,
        {
          id: newId,
          name: `SFX Layer ${nextIdx - 2 > 0 ? nextIdx - 2 : nextIdx + 1}`,
          kind: 'custom',
          color,
          volume: 85,
          muted: false,
          visible: true,
          locked: false,
          emptyNote: 'Add sound effects or custom audio clips',
          clips: [],
        },
      ],
    }))
    setSelectedTrackId(newId)
    showToast('Added new audio track to timeline.', 'success')
  }

  function handleDeleteTrack(track) {
    const isCore = ['original', 'foley', 'ambience', 'sfx'].includes(track.kind)
    if (isCore) {
      if ((track.clips || []).length === 0) return
      commitDocChange((doc) => ({
        ...doc,
        tracks: doc.tracks.map((t) => (t.id === track.id ? { ...t, clips: [] } : t)),
      }))
      showToast(`Cleared clips from "${track.name}".`, 'info')
      return
    }
    commitDocChange((doc) => ({
      ...doc,
      tracks: doc.tracks.filter((t) => t.id !== track.id),
    }))
    if (selectedTrackId === track.id) {
      setSelectedTrackId(tracks[0]?.id || null)
    }
    showToast(`Removed track "${track.name}".`, 'info')
  }

  function handleRemoveClip(trackId, clipId) {
    commitDocChange((doc) => ({
      ...doc,
      tracks: doc.tracks.map((t) =>
        t.id === trackId
          ? { ...t, clips: (t.clips || []).filter((c) => c.id !== clipId) }
          : t
      ),
    }))
    if (selectedClipId === clipId) {
      setSelectedClipId(null)
    }
  }

  function handleSetMasterSetting(patch, live = false) {
    const fn = live ? updateDocLive : commitDocChange
    fn((doc) => ({
      ...doc,
      masterSettings: { ...doc.masterSettings, ...patch },
    }))
  }

  // Add library or uploaded item cleanly to appropriate timeline track
  function handleAddSoundToTimeline(item) {
    let targetTrack = tracks.find((t) => t.id === selectedTrackId)
    const isAmbience = (item.category || '').toLowerCase().includes('ambience')
    if (isAmbience) {
      targetTrack = tracks.find((t) => t.kind === 'ambience') || targetTrack
    } else if (!targetTrack || !['sfx', 'ambience', 'custom'].includes(targetTrack.kind)) {
      targetTrack = tracks.find((t) => t.kind === 'sfx') || tracks[tracks.length - 1]
    }
    if (!targetTrack) return

    const newClip = createClipFromLibraryItem(item, playheadRef.current, targetTrack.color)
    commitDocChange((doc) => ({
      ...doc,
      tracks: doc.tracks.map((t) =>
        t.id === targetTrack.id ? { ...t, clips: [...(t.clips || []), newClip] } : t
      ),
    }))
    setSelectedTrackId(targetTrack.id)
    setSelectedClipId(newClip.id)
    preloadStudioAudio(
      apiBase,
      [{ clips: [newClip] }],
      getAuthToken()
    ).catch(() => {})
    showToast(`Added "${newClip.name}" to ${targetTrack.name} at ${formatTimecode(newClip.startTime)}.`, 'success')
  }

  function handleReplaceSelectedClipAudio(item) {
    if (!selectedClip) return
    const dur = Math.max(0.2, Number(item.duration || 2.0))
    updateSelectedClip({
      name: item.name || item.filename,
      filename: item.filename || item.name,
      audioUrl: item.audio_url,
      sourceDuration: dur,
      trimStart: 0,
      trimEnd: dur,
      peaks: Array.isArray(item.peaks) ? item.peaks : [],
      detectedAction: item.category || selectedClip.clip.detectedAction,
    })
    preloadStudioAudio(apiBase, [{ clips: [{ audioUrl: item.audio_url }] }], getAuthToken()).catch(() => {})
    setReplaceModalOpen(false)
    showToast(`Replaced clip audio with "${item.filename || item.name}".`, 'success')
  }

  // Upload custom audio file (.wav/.mp3/.ogg/.flac/.m4a/.aac)
  async function handleCustomAudioFileSelected(e, replaceMode = false) {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    const token = getAuthToken()
    if (!token) return

    setUploadingAudio(true)
    try {
      const form = new FormData()
      form.append('file', file)
      const res = await fetch(`${apiBase}/studio/upload-audio`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: form,
      })
      const data = await res.json()
      if (!res.ok || !data?.ok) {
        throw new Error(data?.detail || 'Audio upload failed.')
      }
      const asset = { ...data.audio, category: 'Custom Upload' }
      if (replaceMode && selectedClip) {
        handleReplaceSelectedClipAudio(asset)
      } else {
        handleAddSoundToTimeline(asset)
      }
    } catch (err) {
      showToast(err?.message || 'Could not upload audio file.', 'error')
    } finally {
      setUploadingAudio(false)
    }
  }

  // Audition sound effect inside Sound Library
  async function handleTogglePreviewLibraryItem(item) {
    if (previewingSound?.id === item.id) {
      stopSoundLibraryPreview()
      setPreviewingSound(null)
      return
    }
    pausePlaybackEngine()
    setPreviewingSound(item)
    const token = getAuthToken()
    const res = await playSoundLibraryPreview(
      apiBase,
      item.audio_url,
      0.85,
      () => setPreviewingSound((curr) => (curr?.id === item.id ? null : curr)),
      token
    )
    if (!res) {
      setPreviewingSound(null)
      showToast(`Unable to preview "${item.filename}".`, 'error')
    }
  }

  // Render real FFmpeg Preview Mix on FastAPI
  async function handleRenderPreviewMix() {
    if (!studioProject?.id) return
    if (!studioProject?.has_real_video) {
      showToast('FFmpeg mix preview requires a real uploaded video. Live Web Audio playback is active for this demo.', 'info')
      return
    }
    const token = getAuthToken()
    if (!token) return

    pausePlaybackEngine()
    setPreviewRendering(true)
    try {
      const snap = docPresentRef.current
      const res = await fetch(`${apiBase}/studio/projects/${studioProject.id}/preview`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          title: snap.title,
          tracks: snap.tracks,
          master_settings: snap.masterSettings,
        }),
      })
      const data = await res.json()
      if (!res.ok || !data?.ok) {
        throw new Error(data?.detail || 'FFmpeg preview render failed.')
      }
      setRenderedPreviewUrl(data.preview_url)
      setPreviewFresh(true)
      setPlayheadTime(0)
      showToast(`FFmpeg mix preview ready (${data.render_seconds}s)! Playing rendered audio.`, 'success')

      // Auto-start playback of the freshly rendered preview video
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.currentTime = 0
          videoRef.current.muted = false
          videoRef.current.volume = Math.max(0, Math.min(1, masterVolume / 100))
          videoRef.current.playbackRate = playbackSpeed
          videoRef.current.play().catch(() => {})
          setIsPlaying(true)
        }
      }, 150)
    } catch (err) {
      showToast(err?.message || 'Preview render error.', 'error')
    } finally {
      setPreviewRendering(false)
    }
  }

  // Export Final Video via FastAPI + FFmpeg + PostgreSQL
  async function handleExportFinalVideo() {
    if (!studioProject?.id) return
    const token = getAuthToken()
    if (!token) return

    pausePlaybackEngine()
    setExportModalOpen(true)

    if (!studioProject?.has_real_video) {
      setExportState({
        running: false,
        startedAt: null,
        stage: '',
        error:
          'No source video file is stored on disk for this demo item. Upload and process a real video first on the Upload page to export with FFmpeg.',
        activeExport: exportsList[0] || null,
      })
      return
    }

    setExportState({
      running: true,
      startedAt: Date.now(),
      stage: 'Mixing audio tracks, fades & peak limiter and muxing video with FFmpeg...',
      error: '',
      activeExport: null,
    })

    try {
      const snap = docPresentRef.current
      const res = await fetch(`${apiBase}/studio/projects/${studioProject.id}/export`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          title: snap.title,
          tracks: snap.tracks,
          master_settings: snap.masterSettings,
        }),
      })
      const data = await res.json()

      if (!res.ok || !data?.ok) {
        throw new Error(data?.detail || 'FFmpeg export failed.')
      }

      const exp = data.export
      setExportsList((prev) => [exp, ...prev.filter((e) => e.id !== exp.id)])
      setSaveStatus('saved')
      setLastSavedText(`Exported v${exp.version_number}`)
      setExportState({
        running: false,
        startedAt: null,
        stage: `Export v${exp.version_number} completed in ${exp.render_seconds}s`,
        error: '',
        activeExport: exp,
      })
      refreshProjects()
      showToast(`Exported final video v${exp.version_number} cleanly!`, 'success')
    } catch (err) {
      setExportState({
        running: false,
        startedAt: null,
        stage: '',
        error: err?.message || 'Unable to render final exported video.',
        activeExport: exportsList[0] || null,
      })
    }
  }

  async function handleDownloadExport(exp) {
    if (!exp?.output_url) return
    const url = resolveMediaUrl(apiBase, exp.output_url)
    try {
      const res = await fetch(url)
      if (!res.ok) throw new Error('Download failed')
      const blob = await res.blob()
      const blobUrl = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = blobUrl
      link.download = exp.output_filename || `mimic_export_v${exp.version_number}.mp4`
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      URL.revokeObjectURL(blobUrl)
    } catch {
      window.open(url, '_blank', 'noopener,noreferrer')
    }
  }

  function handleToggleFullscreen() {
    const el = previewCardRef.current
    if (!el) return
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {})
    } else if (el.requestFullscreen) {
      el.requestFullscreen().catch(() => {})
    }
  }

  function handleRulerClick(e) {
    const rect = e.currentTarget.getBoundingClientRect()
    const x = Math.max(0, e.clientX - rect.left)
    const sec = x / pixelsPerSec
    seekToTime(sec)
  }

  // Filtered sound categories for Sound Library
  const filteredCategories = useMemo(() => {
    const q = librarySearch.trim().toLowerCase()
    return soundCategories.map((cat) => {
      if (!q) return cat
      const matchesCat = cat.name.toLowerCase().includes(q)
      const matchedItems = (cat.items || []).filter(
        (item) =>
          matchesCat ||
          item.name.toLowerCase().includes(q) ||
          item.filename.toLowerCase().includes(q)
      )
      return { ...cat, items: matchedItems }
    })
  }, [soundCategories, librarySearch])

  const allLibraryItems = useMemo(
    () => soundCategories.flatMap((c) => c.items || []),
    [soundCategories]
  )

  const rulerTicks = useMemo(
    () => buildRulerTicks(timelineTotalSec, pixelsPerSec),
    [timelineTotalSec, pixelsPerSec]
  )

  const canvasWidthPx = Math.max(640, Math.round(timelineTotalSec * pixelsPerSec))
  const resolutionLabel = studioProject?.height ? `${studioProject.height}p` : '1080p'

  const clipTrimmedDur = selectedClip ? getClipDuration(selectedClip.clip) : 0
  const clipEndTimeline = selectedClip
    ? +(Number(selectedClip.clip.startTime || 0) + clipTrimmedDur).toFixed(2)
    : 0

  return (
    <AppShell studioMode>
      <div className="studio-shell">
        <input
          ref={audioUploadInputRef}
          type="file"
          accept=".wav,.mp3,.ogg,.flac,.m4a,.aac,audio/*"
          style={{ display: 'none' }}
          onChange={(e) => handleCustomAudioFileSelected(e, replaceModalOpen)}
        />

        {/* ─── A. Studio Top Navigation Bar ─── */}
        <header className="studio-topbar">
          <div className="studio-topbar-left">
            <button
              type="button"
              className="studio-back-btn"
              onClick={() => navigate('/dashboard')}
            >
              <IconArrowLeft size={15} /> Back to Dashboard
            </button>

            <span className="studio-divider-v" />

            <div className="studio-project-title-wrap">
              <span className="studio-project-prefix">Project:</span>
              {editingTitle ? (
                <input
                  type="text"
                  className="studio-title-input"
                  value={titleDraft}
                  autoFocus
                  onChange={(e) => setTitleDraft(e.target.value)}
                  onBlur={finishEditingTitle}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') finishEditingTitle()
                    if (e.key === 'Escape') setEditingTitle(false)
                  }}
                />
              ) : (
                <button
                  type="button"
                  className="studio-project-name-btn"
                  onClick={startEditingTitle}
                  title="Click to rename project"
                >
                  <span>{title}</span>
                  <IconEdit size={13} />
                </button>
              )}

              {projects.filter((p) => Number.isInteger(Number(p.id))).length > 1 && (
                <select
                  className="studio-project-switcher"
                  value={studioProject?.id || ''}
                  onChange={(e) => handleSwitchProject(e.target.value)}
                  aria-label="Switch project"
                >
                  {projects
                    .filter((p) => Number.isInteger(Number(p.id)))
                    .map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.title}
                      </option>
                    ))}
                </select>
              )}
            </div>
          </div>

          <div className="studio-topbar-center">
            <button
              type="button"
              className={`studio-save-badge is-${saveStatus}`}
              onClick={() => handleSaveProject(false, 'Manual Studio save')}
              title="Click to save edits to PostgreSQL"
            >
              {saveStatus === 'saved' && <IconCheck size={13} />}
              <span>
                {saveStatus === 'saving'
                  ? 'Saving...'
                  : saveStatus === 'dirty'
                    ? 'Unsaved changes'
                    : lastSavedText}
              </span>
            </button>
          </div>

          <div className="studio-topbar-right">
            <button
              type="button"
              className="studio-icon-btn"
              onClick={handleUndo}
              disabled={docHistory.past.length === 0}
              title="Undo (Ctrl+Z)"
              aria-label="Undo"
            >
              <IconUndo size={15} />
            </button>
            <button
              type="button"
              className="studio-icon-btn"
              onClick={handleRedo}
              disabled={docHistory.future.length === 0}
              title="Redo (Ctrl+Shift+Z)"
              aria-label="Redo"
            >
              <IconRedo size={15} />
            </button>

            {exportsList.length > 0 && (
              <button
                type="button"
                className="studio-exports-btn"
                onClick={() => {
                  setExportState({
                    running: false,
                    startedAt: null,
                    stage: 'Previous exports ready',
                    error: '',
                    activeExport: exportsList[0],
                  })
                  setExportModalOpen(true)
                }}
              >
                <IconFilm size={14} /> Exports ({exportsList.length})
              </button>
            )}

            <span className="studio-divider-v" />

            <button
              type="button"
              className="studio-export-cta"
              onClick={handleExportFinalVideo}
              disabled={loadingProject || exportState.running}
            >
              <IconDownload size={15} /> Export Final Video
            </button>
          </div>
        </header>

        {loadingProject ? (
          <div className="studio-loading-center">Loading Edit Studio tracks and real audio waveforms...</div>
        ) : projectError ? (
          <div className="studio-loading-center">
            <div className="studio-error-banner" style={{ maxWidth: 480 }}>
              {projectError}
            </div>
          </div>
        ) : (
          /* ─── Main Studio Workspace ─── */
          <div className={`studio-workspace ${libraryCollapsed ? 'library-collapsed' : ''}`}>
            {/* Left/Center Main Stage */}
            <div className="studio-stage">
              {/* ─── B. Video Preview Panel ─── */}
              <section className="studio-preview-card" ref={previewCardRef}>
                <div className="studio-preview-top-overlay">
                  <div className="studio-overlay-pills">
                    <span className="studio-pill">{resolutionLabel}</span>
                    {previewFresh && renderedPreviewUrl ? (
                      <button
                        type="button"
                        className="studio-pill is-preview-active"
                        onClick={() => setPreviewFresh(false)}
                        title="Currently playing FFmpeg rendered preview. Click to switch back to live multitrack monitor."
                      >
                        FFmpeg Preview Active (Switch to Live Mix)
                      </button>
                    ) : (
                      <span className="studio-pill">Live Multitrack Monitor</span>
                    )}
                  </div>

                  <div className="studio-overlay-pills">
                    <select
                      className="studio-pill-select"
                      value={playbackSpeed}
                      onChange={(e) =>
                        handleSetMasterSetting({ playbackSpeed: Number(e.target.value) })
                      }
                      aria-label="Playback speed"
                    >
                      <option value={0.5}>0.5x</option>
                      <option value={1}>1.0x</option>
                      <option value={1.25}>1.25x</option>
                      <option value={1.5}>1.5x</option>
                      <option value={2}>2.0x</option>
                    </select>
                  </div>
                </div>

                <div className="studio-preview-viewport">
                  {activeVideoSrc ? (
                    <video
                      ref={videoRef}
                      className="studio-preview-video"
                      src={activeVideoSrc}
                      playsInline
                      preload="metadata"
                      onLoadedMetadata={(e) => {
                        const d = e.currentTarget.duration
                        if (Number.isFinite(d) && d > 0) {
                          setVideoDuration(+d.toFixed(2))
                        }
                      }}
                      onClick={togglePlayPause}
                    />
                  ) : (
                    <div className="studio-preview-demo-wrap" onClick={togglePlayPause}>
                      <ProjectThumb
                        theme={studioProject?.theme || 'walking'}
                        showPlay={false}
                        playing={isPlaying}
                      />
                    </div>
                  )}
                </div>

                <div className="studio-video-controls">
                  <button
                    type="button"
                    className="studio-circle-play"
                    onClick={togglePlayPause}
                    aria-label={isPlaying ? 'Pause' : 'Play'}
                  >
                    {isPlaying ? <IconPause size={15} /> : <IconPlay size={15} />}
                  </button>

                  <div className="studio-timecode">
                    {formatTimecode(playheadTime)} <span>/ {formatTimecode(playbackDuration)}</span>
                  </div>

                  <input
                    type="range"
                    className="studio-scrub-slider"
                    min={0}
                    max={playbackDuration}
                    step={0.02}
                    value={Math.min(playheadTime, playbackDuration)}
                    onChange={(e) => seekToTime(Number(e.target.value))}
                    aria-label="Seek video timeline"
                  />

                  <div className="studio-vol-inline" title="Master Output Volume">
                    <button
                      type="button"
                      className="studio-ghost-icon-btn"
                      onClick={() =>
                        handleSetMasterSetting({ masterVolume: masterVolume === 0 ? 100 : 0 })
                      }
                      aria-label="Mute master audio"
                    >
                      {masterVolume === 0 ? <IconMute size={16} /> : <IconVolume size={16} />}
                    </button>
                    <input
                      type="range"
                      className="studio-vol-slider-sm"
                      min={0}
                      max={150}
                      value={masterVolume}
                      onPointerDown={beginSliderHold}
                      onPointerUp={endSliderHold}
                      onChange={(e) =>
                        handleSetMasterSetting({ masterVolume: Number(e.target.value) }, true)
                      }
                      aria-label="Master volume"
                    />
                  </div>

                  <button
                    type="button"
                    className="studio-ghost-icon-btn"
                    onClick={handleToggleFullscreen}
                    title="Fullscreen preview"
                    aria-label="Fullscreen preview"
                  >
                    <IconMaximize size={15} />
                  </button>
                </div>
              </section>

              {/* ─── C. Multitrack Audio Timeline ─── */}
              <section className="studio-timeline-card">
                <div className="studio-timeline-toolbar">
                  <div className="timeline-zoom-group">
                    <button
                      type="button"
                      className="studio-ghost-icon-btn"
                      onClick={() =>
                        handleSetMasterSetting({ zoom: Math.max(50, zoom - 25) })
                      }
                      title="Zoom out timeline"
                      aria-label="Zoom out"
                    >
                      <IconZoomOut size={14} />
                    </button>
                    <input
                      type="range"
                      className="timeline-zoom-range"
                      min={50}
                      max={300}
                      step={5}
                      value={zoom}
                      onChange={(e) =>
                        handleSetMasterSetting({ zoom: Number(e.target.value) }, true)
                      }
                      aria-label="Timeline zoom level"
                    />
                    <button
                      type="button"
                      className="studio-ghost-icon-btn"
                      onClick={() =>
                        handleSetMasterSetting({ zoom: Math.min(300, zoom + 25) })
                      }
                      title="Zoom in timeline"
                      aria-label="Zoom in"
                    >
                      <IconZoomIn size={14} />
                    </button>
                  </div>

                  <div className="timeline-transport-mini">
                    <button
                      type="button"
                      className="studio-ghost-icon-btn"
                      onClick={() => stepFrame(-1)}
                      title="Previous frame"
                      aria-label="Previous frame"
                    >
                      <IconSkipBack size={14} />
                    </button>
                    <button
                      type="button"
                      className="studio-ghost-icon-btn"
                      onClick={stopPlayback}
                      title="Stop"
                      aria-label="Stop"
                    >
                      <IconStop size={13} />
                    </button>
                    <button
                      type="button"
                      className="studio-ghost-icon-btn"
                      onClick={togglePlayPause}
                      title={isPlaying ? 'Pause' : 'Play'}
                      aria-label={isPlaying ? 'Pause' : 'Play'}
                    >
                      {isPlaying ? <IconPause size={14} /> : <IconPlay size={14} />}
                    </button>
                    <button
                      type="button"
                      className="studio-ghost-icon-btn"
                      onClick={() => stepFrame(1)}
                      title="Next frame"
                      aria-label="Next frame"
                    >
                      <IconSkipForward size={14} />
                    </button>
                  </div>

                  <div className="timeline-actions-mini">
                    <button
                      type="button"
                      className="studio-mini-btn"
                      onClick={handleAddTrack}
                    >
                      <IconPlus size={13} /> Add Track
                    </button>
                    <select
                      className="studio-pill-select"
                      value={zoom}
                      onChange={(e) => handleSetMasterSetting({ zoom: Number(e.target.value) })}
                      aria-label="Zoom preset"
                    >
                      <option value={75}>Zoom: 75%</option>
                      <option value={100}>Zoom: 100%</option>
                      <option value={150}>Zoom: 150%</option>
                      <option value={200}>Zoom: 200%</option>
                    </select>
                  </div>
                </div>

                <div className="studio-tracks-body">
                  {/* Fixed Left Track Header Column */}
                  <div className="studio-track-headers">
                    <div className="studio-ruler-corner">
                      <span>Tracks ({tracks.length})</span>
                    </div>

                    {tracks.map((track) => {
                      const isSel = selectedTrackId === track.id
                      return (
                        <div
                          key={track.id}
                          className={`studio-track-header ${isSel ? 'is-selected' : ''} ${track.muted ? 'is-muted' : ''}`}
                          onClick={() => {
                            setSelectedTrackId(track.id)
                            if (track.clips?.[0]) {
                              setSelectedClipId(track.clips[0].id)
                            }
                          }}
                        >
                          <div className="track-title-row">
                            <span className={`track-color-badge color-${track.color || 'purple'}`}>
                              {renderTrackBadgeIcon(track.kind)}
                            </span>
                            <span className="track-name-label" title={track.name}>
                              {track.name}
                            </span>
                            {(track.kind === 'custom' || (track.clips || []).length > 0) && (
                              <button
                                type="button"
                                className="track-delete-btn"
                                title={
                                  track.kind === 'custom' ? 'Delete track' : 'Clear clips on track'
                                }
                                onClick={(e) => {
                                  e.stopPropagation()
                                  handleDeleteTrack(track)
                                }}
                                aria-label={`Delete or clear ${track.name}`}
                              >
                                <IconTrash size={12} />
                              </button>
                            )}
                          </div>

                          <div
                            className="track-controls-row"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <button
                              type="button"
                              className={`track-icon-toggle ${track.muted ? 'is-muted-active' : ''}`}
                              title={track.muted ? 'Unmute track' : 'Mute track'}
                              onClick={() => updateTrackProp(track.id, { muted: !track.muted })}
                              aria-label={track.muted ? 'Unmute track' : 'Mute track'}
                            >
                              {track.muted ? <IconMute size={13} /> : <IconVolume size={13} />}
                            </button>

                            <button
                              type="button"
                              className="track-icon-toggle"
                              title={track.visible === false ? 'Show track' : 'Hide / disable track'}
                              onClick={() =>
                                updateTrackProp(track.id, { visible: track.visible === false })
                              }
                              aria-label="Toggle track visibility"
                            >
                              <IconEye size={13} closed={track.visible === false} />
                            </button>

                            <input
                              type="range"
                              className="track-vol-slider"
                              min={0}
                              max={150}
                              value={track.volume ?? 100}
                              onPointerDown={beginSliderHold}
                              onPointerUp={endSliderHold}
                              onChange={(e) =>
                                updateTrackProp(track.id, { volume: Number(e.target.value) }, true)
                              }
                              aria-label={`${track.name} volume`}
                            />
                            <span className="track-vol-pct">{track.volume ?? 100}%</span>
                          </div>
                        </div>
                      )
                    })}
                  </div>

                  {/* Horizontally Scrollable Ruler + Lanes + Clips */}
                  <div className="studio-timeline-scroll" ref={timelineScrollRef}>
                    <div
                      className="studio-timeline-canvas"
                      style={{ width: `${canvasWidthPx}px` }}
                    >
                      <div className="studio-time-ruler" onClick={handleRulerClick}>
                        {rulerTicks.map((tick) => (
                          <div
                            key={tick.time}
                            className={`ruler-tick ${tick.major ? 'is-major' : ''}`}
                            style={{ left: `${tick.left}px` }}
                          >
                            <span className="ruler-tick-label">{tick.label}</span>
                            <span className="ruler-tick-line" />
                          </div>
                        ))}
                      </div>

                      <div className="studio-lanes-wrap">
                        {tracks.map((track) => {
                          const isTrackSel = selectedTrackId === track.id
                          return (
                            <div
                              key={track.id}
                              className={`studio-lane ${isTrackSel ? 'is-selected' : ''} ${track.visible === false ? 'is-hidden' : ''}`}
                              onClick={(e) => {
                                setSelectedTrackId(track.id)
                                if (e.target === e.currentTarget) {
                                  handleRulerClick(e)
                                }
                              }}
                            >
                              {(track.clips || []).length === 0 ? (
                                <span className="studio-lane-empty">
                                  {track.emptyNote || 'Add audio from Sound Library'}
                                </span>
                              ) : (
                                (track.clips || []).map((clip) => {
                                  const dur = getClipDuration(clip)
                                  const leftPx = Math.max(0, Number(clip.startTime || 0) * pixelsPerSec)
                                  const widthPx = Math.max(46, dur * pixelsPerSec)
                                  const isClipSel = selectedClipId === clip.id
                                  const effectiveVol =
                                    ((clip.volume ?? 100) / 100) * ((track.volume ?? 100) / 100)
                                  const waveBars = Math.max(18, Math.min(96, Math.round(widthPx / 5)))

                                  return (
                                    <div
                                      key={clip.id}
                                      className={`studio-clip color-${clip.color || track.color || 'purple'} ${isClipSel ? 'is-selected' : ''} ${clip.muted || track.muted ? 'is-muted' : ''}`}
                                      style={{ left: `${leftPx}px`, width: `${widthPx}px` }}
                                      onPointerDown={(e) => startClipDrag(e, track.id, clip, 'move')}
                                      title={`${clip.filename || clip.name} (${dur.toFixed(1)}s) — Drag to reposition, drag edges to trim`}
                                    >
                                      <div
                                        className="clip-handle clip-handle-left"
                                        onPointerDown={(e) =>
                                          startClipDrag(e, track.id, clip, 'trim-left')
                                        }
                                        title="Drag to trim clip start"
                                      />
                                      <div className="studio-clip-top">
                                        <span className="studio-clip-title">
                                          {clip.filename || clip.name} ({dur.toFixed(1)}s)
                                        </span>
                                        <div className="studio-clip-tags">
                                          {widthPx >= 95 && clip.normalize && (
                                            <span className="clip-tag-badge">NORM</span>
                                          )}
                                          {widthPx >= 95 && clip.fadeIn && (
                                            <span className="clip-tag-badge">FI</span>
                                          )}
                                          {widthPx >= 95 && clip.fadeOut && (
                                            <span className="clip-tag-badge">FO</span>
                                          )}
                                          <button
                                            type="button"
                                            className="clip-remove-x"
                                            onPointerDown={(e) => e.stopPropagation()}
                                            onClick={(e) => {
                                              e.stopPropagation()
                                              handleRemoveClip(track.id, clip.id)
                                            }}
                                            title="Remove clip"
                                            aria-label="Remove clip"
                                          >
                                            <IconClose size={10} />
                                          </button>
                                        </div>
                                      </div>

                                      <div className="studio-clip-wave">
                                        <SoundWaveform
                                          bars={waveBars}
                                          peaks={clip.peaks}
                                          animate={false}
                                          height={28}
                                          volume={effectiveVol}
                                          fadeIn={Boolean(clip.fadeIn)}
                                          fadeOut={Boolean(clip.fadeOut)}
                                          colorVariant={clip.color || track.color || 'purple'}
                                        />
                                      </div>

                                      <div
                                        className="clip-handle clip-handle-right"
                                        onPointerDown={(e) =>
                                          startClipDrag(e, track.id, clip, 'trim-right')
                                        }
                                        title="Drag to trim clip end"
                                      />
                                    </div>
                                  )
                                })
                              )}
                            </div>
                          )
                        })}

                        {/* Vertical Synced Playhead */}
                        <div
                          className="studio-playhead"
                          style={{ left: `${playheadTime * pixelsPerSec}px` }}
                        >
                          <div className="studio-playhead-head" />
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            </div>

            {/* ─── D. Foley Editing Panel (Inspector) ─── */}
            <aside className="studio-side-card">
              <div className="studio-card-head">
                <div className="studio-card-title">
                  <IconWaveform size={15} /> Audio Clip Details
                </div>
                {selectedClip && (
                  <span className="clip-tag-badge">{selectedClip.track.name}</span>
                )}
              </div>

              {!selectedClip ? (
                <div className="inspector-empty-state">
                  <IconSliders size={26} />
                  <p>Select any audio clip on the timeline or add one from the Sound Library.</p>
                </div>
              ) : (
                <div className="studio-card-body">
                  {/* Foley Information */}
                  <div className="inspector-meta-grid">
                    <div className="inspector-meta-row">
                      <label>Foley Prompt</label>
                      <span
                        className="inspector-prompt-pill"
                        title={selectedClip.clip.foleyPrompt || studioProject?.foley_prompt || '—'}
                      >
                        {selectedClip.clip.foleyPrompt || studioProject?.foley_prompt || '—'}
                      </span>
                    </div>
                    <textarea
                      rows={2}
                      className="inspector-prompt-input"
                      value={selectedClip.clip.foleyPrompt || ''}
                      placeholder="Notes or Foley description..."
                      onChange={(e) => updateSelectedClip({ foleyPrompt: e.target.value })}
                    />

                    <div className="inspector-meta-row">
                      <label>Detected Action</label>
                      <span>{selectedClip.clip.detectedAction || studioProject?.action || '—'}</span>
                    </div>

                    <div className="inspector-meta-row">
                      <label>Audio File</label>
                      <span className="inspector-mono" title={selectedClip.clip.filename}>
                        {selectedClip.clip.filename || selectedClip.clip.name}
                      </span>
                    </div>

                    <div className="inspector-meta-row">
                      <label>Duration</label>
                      <span>
                        {formatTimecode(clipTrimmedDur)} /{' '}
                        {formatTimecode(selectedClip.clip.sourceDuration || clipTrimmedDur)}
                      </span>
                    </div>
                  </div>

                  {/* Volume Control */}
                  <div className="inspector-section">
                    <div className="inspector-section-head">
                      <span>Volume</span>
                    </div>
                    <div className="inspector-vol-row">
                      <IconVolume size={15} />
                      <input
                        type="range"
                        min={0}
                        max={150}
                        value={selectedClip.clip.volume ?? 100}
                        onPointerDown={beginSliderHold}
                        onPointerUp={endSliderHold}
                        onChange={(e) =>
                          updateSelectedClip({ volume: Number(e.target.value) }, true)
                        }
                        aria-label="Clip volume"
                      />
                      <span className="inspector-pct-pill">
                        {selectedClip.clip.volume ?? 100}%
                      </span>
                    </div>
                  </div>

                  {/* Timing Controls */}
                  <div className="inspector-section">
                    <div className="inspector-section-head">
                      <span>Timing</span>
                    </div>
                    <div className="timing-grid">
                      <div className="timing-box">
                        <label>Start (s)</label>
                        <input
                          type="number"
                          step={0.1}
                          min={0}
                          className="timing-num-input"
                          value={Number(selectedClip.clip.startTime || 0)}
                          onChange={(e) =>
                            updateSelectedClip({
                              startTime: Math.max(0, Number(e.target.value) || 0),
                            })
                          }
                        />
                      </div>

                      <div className="timing-box">
                        <label>End (s)</label>
                        <input
                          type="number"
                          step={0.1}
                          min={Number(selectedClip.clip.startTime || 0) + 0.1}
                          className="timing-num-input"
                          value={clipEndTimeline}
                          onChange={(e) => {
                            const desiredEnd = Number(e.target.value) || 0
                            const desiredDur = Math.max(
                              0.1,
                              desiredEnd - Number(selectedClip.clip.startTime || 0)
                            )
                            const trimStart = Number(selectedClip.clip.trimStart || 0)
                            const maxEnd = Math.max(
                              trimStart + 0.1,
                              Number(selectedClip.clip.sourceDuration || 1)
                            )
                            const nextTrimEnd = Math.min(maxEnd, +(trimStart + desiredDur).toFixed(2))
                            updateSelectedClip({ trimEnd: nextTrimEnd })
                          }}
                        />
                      </div>
                    </div>

                    <div className="offset-nudge-row">
                      <div className="timing-box" style={{ flex: 1 }}>
                        <label>Source Offset / Trim In (s)</label>
                        <input
                          type="number"
                          step={0.1}
                          min={0}
                          max={Math.max(0, Number(selectedClip.clip.trimEnd || 1) - 0.1)}
                          className="timing-num-input"
                          value={Number(selectedClip.clip.trimStart || 0)}
                          onChange={(e) => {
                            const trimEnd = Number(selectedClip.clip.trimEnd || 1)
                            const nextTrimStart = Math.max(
                              0,
                              Math.min(trimEnd - 0.1, Number(e.target.value) || 0)
                            )
                            updateSelectedClip({ trimStart: +nextTrimStart.toFixed(2) })
                          }}
                        />
                      </div>
                      <div className="offset-nudge-btns">
                        <button
                          type="button"
                          className="nudge-pill"
                          onClick={() =>
                            updateSelectedClip({
                              startTime: Math.max(
                                0,
                                +(Number(selectedClip.clip.startTime || 0) - 0.5).toFixed(2)
                              ),
                            })
                          }
                          title="Move clip 0.5s earlier"
                        >
                          -0.5s
                        </button>
                        <button
                          type="button"
                          className="nudge-pill"
                          onClick={() =>
                            updateSelectedClip({
                              startTime: +(Number(selectedClip.clip.startTime || 0) + 0.5).toFixed(2),
                            })
                          }
                          title="Move clip 0.5s later"
                        >
                          +0.5s
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Audio Effects */}
                  <div className="inspector-section">
                    <div className="inspector-section-head">
                      <span>Audio Effects</span>
                    </div>

                    <div className="effect-row">
                      <div className="effect-row-label">
                        <span>Fade In</span>
                        {selectedClip.clip.fadeIn && (
                          <button
                            type="button"
                            className="fade-sec-chip"
                            onClick={() => {
                              const cur = Number(selectedClip.clip.fadeInDuration || 0.5)
                              const next = cur >= 1.5 ? 0.3 : +(cur + 0.3).toFixed(1)
                              updateSelectedClip({ fadeInDuration: next })
                            }}
                            title="Click to cycle fade-in duration"
                          >
                            {selectedClip.clip.fadeInDuration || 0.5}s
                          </button>
                        )}
                      </div>
                      <button
                        type="button"
                        className={`studio-toggle ${selectedClip.clip.fadeIn ? 'is-on' : ''}`}
                        onClick={() =>
                          updateSelectedClip({ fadeIn: !selectedClip.clip.fadeIn })
                        }
                        aria-label="Toggle Fade In"
                      >
                        <span className="studio-toggle-thumb" />
                      </button>
                    </div>

                    <div className="effect-row">
                      <div className="effect-row-label">
                        <span>Fade Out</span>
                        {selectedClip.clip.fadeOut && (
                          <button
                            type="button"
                            className="fade-sec-chip"
                            onClick={() => {
                              const cur = Number(selectedClip.clip.fadeOutDuration || 0.5)
                              const next = cur >= 1.5 ? 0.3 : +(cur + 0.3).toFixed(1)
                              updateSelectedClip({ fadeOutDuration: next })
                            }}
                            title="Click to cycle fade-out duration"
                          >
                            {selectedClip.clip.fadeOutDuration || 0.5}s
                          </button>
                        )}
                      </div>
                      <button
                        type="button"
                        className={`studio-toggle ${selectedClip.clip.fadeOut ? 'is-on' : ''}`}
                        onClick={() =>
                          updateSelectedClip({ fadeOut: !selectedClip.clip.fadeOut })
                        }
                        aria-label="Toggle Fade Out"
                      >
                        <span className="studio-toggle-thumb" />
                      </button>
                    </div>

                    <div className="effect-row">
                      <div className="effect-row-label">
                        <span>Normalize</span>
                      </div>
                      <button
                        type="button"
                        className={`studio-toggle ${selectedClip.clip.normalize ? 'is-on' : ''}`}
                        onClick={() =>
                          updateSelectedClip({ normalize: !selectedClip.clip.normalize })
                        }
                        aria-label="Toggle Normalize"
                      >
                        <span className="studio-toggle-thumb" />
                      </button>
                    </div>
                  </div>

                  {/* Quick Clip Actions */}
                  <div className="inspector-actions">
                    <button
                      type="button"
                      className={`studio-btn-secondary ${selectedClip.clip.muted ? 'is-active-mute' : ''}`}
                      onClick={() =>
                        updateSelectedClip({ muted: !selectedClip.clip.muted })
                      }
                    >
                      {selectedClip.clip.muted ? <IconMute size={14} /> : <IconVolume size={14} />}
                      {selectedClip.clip.muted ? 'Unmute Clip' : 'Mute Clip'}
                    </button>

                    <button
                      type="button"
                      className="studio-btn-outline-purple"
                      onClick={() => setReplaceModalOpen(true)}
                    >
                      <IconRefresh size={14} /> Replace Audio
                    </button>

                    <button
                      type="button"
                      className="studio-btn-secondary"
                      onClick={() =>
                        handleRemoveClip(selectedClip.track.id, selectedClip.clip.id)
                      }
                    >
                      <IconTrash size={14} /> Remove Clip
                    </button>
                  </div>
                </div>
              )}
            </aside>

            {/* ─── E. Expandable Sound Effects Library ─── */}
            {libraryCollapsed ? (
              <div className="studio-library-collapsed-strip">
                <button
                  type="button"
                  className="studio-ghost-icon-btn"
                  onClick={() => setLibraryCollapsed(false)}
                  title="Expand Sound Library"
                  aria-label="Expand Sound Library"
                >
                  <IconChevronDown size={15} />
                </button>
                <span className="studio-collapsed-label">Sound Library</span>
              </div>
            ) : (
              <aside className="studio-side-card">
                <div className="studio-card-head">
                  <div className="studio-card-title">
                    <IconWaveform size={15} /> Sound Library
                  </div>
                  <button
                    type="button"
                    className="studio-ghost-icon-btn"
                    onClick={() => setLibraryCollapsed(true)}
                    title="Collapse Sound Library"
                    aria-label="Collapse Sound Library"
                  >
                    <IconClose size={14} />
                  </button>
                </div>

                <div className="studio-card-body">
                  <div className="studio-search-box">
                    <IconSearch size={14} />
                    <input
                      type="text"
                      className="studio-search-input"
                      placeholder="Search sounds..."
                      value={librarySearch}
                      onChange={(e) => setLibrarySearch(e.target.value)}
                    />
                  </div>

                  <div className="library-categories">
                    {filteredCategories.map((cat) => {
                      const isOpen = Boolean(openCategories[cat.name] || librarySearch.trim())
                      return (
                        <div key={cat.name} className={`library-cat ${isOpen ? 'is-open' : ''}`}>
                          <button
                            type="button"
                            className="library-cat-header"
                            onClick={() =>
                              setOpenCategories((prev) => ({
                                ...prev,
                                [cat.name]: !prev[cat.name],
                              }))
                            }
                          >
                            <span className="library-cat-left">
                              {isOpen ? (
                                <IconChevronDown size={13} />
                              ) : (
                                <IconChevronRight size={13} />
                              )}
                              <span>
                                {cat.name} ({cat.items?.length || 0})
                              </span>
                            </span>
                          </button>

                          {isOpen && (
                            <div className="library-items-list">
                              {cat.items && cat.items.length > 0 ? (
                                cat.items.map((item) => {
                                  const isItemPlaying = previewingSound?.id === item.id
                                  return (
                                    <div key={item.id} className="library-sound-item">
                                      <button
                                        type="button"
                                        className={`library-play-btn ${isItemPlaying ? 'is-playing' : ''}`}
                                        onClick={() => handleTogglePreviewLibraryItem(item)}
                                        aria-label={`Preview ${item.name}`}
                                      >
                                        {isItemPlaying ? (
                                          <IconPause size={11} />
                                        ) : (
                                          <IconPlay size={11} />
                                        )}
                                      </button>
                                      <div className="library-sound-meta">
                                        <span className="library-sound-name" title={item.filename}>
                                          {item.filename}
                                        </span>
                                        <span className="library-sound-dur">
                                          {Number(item.duration || 0).toFixed(1)}s
                                        </span>
                                      </div>
                                      <button
                                        type="button"
                                        className="library-add-btn"
                                        onClick={() => handleAddSoundToTimeline(item)}
                                      >
                                        + Add
                                      </button>
                                    </div>
                                  )
                                })
                              ) : (
                                <div className="library-missing-assets">
                                  {cat.note ||
                                    `Audio assets required in backend/sound_library/${cat.folder}.`}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      )
                    })}
                  </div>
                </div>

                <div className="library-preview-footer">
                  <SoundWaveform
                    bars={44}
                    peaks={previewingSound?.peaks || null}
                    active={Boolean(previewingSound)}
                    animate={Boolean(previewingSound)}
                    height={52}
                    colorVariant="purple"
                  />
                  <div className="library-preview-caption">
                    <span>
                      {previewingSound
                        ? `Playing: ${previewingSound.filename}`
                        : 'Preview any sound before adding'}
                    </span>
                    {previewingSound && (
                      <button
                        type="button"
                        className="nudge-pill"
                        onClick={() => {
                          stopSoundLibraryPreview()
                          setPreviewingSound(null)
                        }}
                      >
                        Stop
                      </button>
                    )}
                  </div>
                  <div className="library-upload-row">
                    <button
                      type="button"
                      className="studio-btn-secondary"
                      disabled={uploadingAudio}
                      onClick={() => {
                        setReplaceModalOpen(false)
                        audioUploadInputRef.current?.click()
                      }}
                    >
                      <IconUploadCloud size={14} />
                      {uploadingAudio ? 'Uploading...' : 'Upload Custom Audio'}
                    </button>
                  </div>
                </div>
              </aside>
            )}
          </div>
        )}

        {/* ─── F. Bottom Editing Control Bar ─── */}
        <footer className="studio-bottombar">
          <div className="studio-bottom-left">
            <button
              type="button"
              className="studio-circle-play"
              onClick={togglePlayPause}
              aria-label={isPlaying ? 'Pause' : 'Play'}
            >
              {isPlaying ? <IconPause size={15} /> : <IconPlay size={15} />}
            </button>
            <button
              type="button"
              className="studio-transport-btn"
              onClick={() => stepFrame(-1)}
              title="Previous frame"
              aria-label="Previous frame"
            >
              <IconSkipBack size={14} />
            </button>
            <button
              type="button"
              className="studio-transport-btn"
              onClick={() => stepFrame(1)}
              title="Next frame"
              aria-label="Next frame"
            >
              <IconSkipForward size={14} />
            </button>
            <button
              type="button"
              className="studio-transport-btn"
              onClick={stopPlayback}
              title="Stop & rewind"
              aria-label="Stop"
            >
              <IconStop size={13} />
            </button>
            <span className="studio-divider-v" />
            <div className="studio-timecode">
              {formatTimecode(playheadTime)} <span>/ {formatTimecode(playbackDuration)}</span>
            </div>
          </div>

          <div className="studio-bottom-right">
            <button
              type="button"
              className="studio-bottom-btn"
              onClick={handleUndo}
              disabled={docHistory.past.length === 0}
            >
              <IconUndo size={14} /> Undo
            </button>
            <button
              type="button"
              className="studio-bottom-btn"
              onClick={handleRedo}
              disabled={docHistory.future.length === 0}
            >
              <IconRedo size={14} /> Redo
            </button>
            <button
              type="button"
              className="studio-bottom-btn"
              onClick={handleRenderPreviewMix}
              disabled={loadingProject || previewRendering}
              title="Mix tracks with FFmpeg and audition exact rendered preview"
            >
              <IconPlay size={13} />
              {previewRendering ? 'Rendering Mix...' : 'Preview Changes'}
            </button>
            <button
              type="button"
              className="studio-save-cta"
              onClick={() => handleSaveProject(false, 'Saved Studio edits')}
              disabled={loadingProject || saveStatus === 'saving'}
            >
              <IconSave size={14} />
              {saveStatus === 'saving' ? 'Saving...' : 'Save Changes'}
            </button>
          </div>
        </footer>

        {/* ─── Replace Audio Picker Modal ─── */}
        {replaceModalOpen && selectedClip && (
          <div className="studio-modal-backdrop" onClick={() => setReplaceModalOpen(false)}>
            <div className="studio-modal-panel" onClick={(e) => e.stopPropagation()}>
              <div className="studio-modal-head">
                <h3>Replace &ldquo;{selectedClip.clip.filename || selectedClip.clip.name}&rdquo;</h3>
                <button
                  type="button"
                  className="studio-ghost-icon-btn"
                  onClick={() => setReplaceModalOpen(false)}
                >
                  <IconClose size={16} />
                </button>
              </div>

              <button
                type="button"
                className="studio-btn-outline-purple"
                disabled={uploadingAudio}
                onClick={() => audioUploadInputRef.current?.click()}
              >
                <IconUploadCloud size={15} />
                {uploadingAudio ? 'Uploading audio file...' : 'Upload Replacement Audio (.wav / .mp3)'}
              </button>

              <div className="studio-replace-list">
                {allLibraryItems.length === 0 ? (
                  <div className="library-missing-assets">
                    No library audio files found. Upload a local audio file above.
                  </div>
                ) : (
                  allLibraryItems.map((item) => (
                    <div key={item.id} className="library-sound-item">
                      <button
                        type="button"
                        className={`library-play-btn ${previewingSound?.id === item.id ? 'is-playing' : ''}`}
                        onClick={() => handleTogglePreviewLibraryItem(item)}
                      >
                        {previewingSound?.id === item.id ? (
                          <IconPause size={11} />
                        ) : (
                          <IconPlay size={11} />
                        )}
                      </button>
                      <div className="library-sound-meta">
                        <span className="library-sound-name">{item.filename}</span>
                        <span className="library-sound-dur">
                          {item.category} • {Number(item.duration || 0).toFixed(1)}s
                        </span>
                      </div>
                      <button
                        type="button"
                        className="library-add-btn"
                        onClick={() => handleReplaceSelectedClipAudio(item)}
                      >
                        Use Audio
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        )}

        {/* ─── FFmpeg Export & History Modal ─── */}
        {exportModalOpen && (
          <div className="studio-modal-backdrop" onClick={() => !exportState.running && setExportModalOpen(false)}>
            <div className="studio-modal-panel" onClick={(e) => e.stopPropagation()}>
              <div className="studio-modal-head">
                <h3>Export Final Video</h3>
                {!exportState.running && (
                  <button
                    type="button"
                    className="studio-ghost-icon-btn"
                    onClick={() => setExportModalOpen(false)}
                  >
                    <IconClose size={16} />
                  </button>
                )}
              </div>

              {exportState.running && (
                <>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 13 }}>
                    <span style={{ color: '#c4b5fd' }}>{exportState.stage}</span>
                    <strong style={{ color: '#f8fafc', fontVariantNumeric: 'tabular-nums' }}>
                      {exportElapsed}s
                    </strong>
                  </div>
                  <IndeterminateBar />
                </>
              )}

              {exportState.error && (
                <div className="studio-error-banner">{exportState.error}</div>
              )}

              {exportState.activeExport && (
                <>
                  <div className="library-preview-caption">
                    <span>
                      Export v{exportState.activeExport.version_number} •{' '}
                      {formatBytes(exportState.activeExport.file_size_bytes)} •{' '}
                      {exportState.activeExport.duration_seconds}s
                    </span>
                    <button
                      type="button"
                      className="studio-save-cta"
                      onClick={() => handleDownloadExport(exportState.activeExport)}
                    >
                      <IconDownload size={14} /> Download MP4
                    </button>
                  </div>
                  <video
                    key={exportState.activeExport.id}
                    className="studio-export-video-player"
                    src={resolveMediaUrl(apiBase, exportState.activeExport.output_url)}
                    controls
                    playsInline
                  />
                </>
              )}

              {exportsList.length > 0 && (
                <div>
                  <p style={{ color: '#94a3b8', fontSize: 12, marginBottom: 6 }}>
                    Saved Export Versions (Original generated Foley remains preserved)
                  </p>
                  <div className="studio-export-list">
                    {exportsList.map((exp) => (
                      <div key={exp.id} className="studio-export-row">
                        <div className="studio-export-row-info">
                          <strong>
                            Version {exp.version_number} — {exp.output_filename}
                          </strong>
                          <small>
                            {formatBytes(exp.file_size_bytes)} • Rendered in{' '}
                            {exp.render_seconds || 0}s
                          </small>
                        </div>
                        <div style={{ display: 'flex', gap: 6 }}>
                          <button
                            type="button"
                            className="nudge-pill"
                            onClick={() =>
                              setExportState((prev) => ({ ...prev, activeExport: exp }))
                            }
                          >
                            Preview
                          </button>
                          <button
                            type="button"
                            className="library-add-btn"
                            onClick={() => handleDownloadExport(exp)}
                          >
                            Download
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  )
}
