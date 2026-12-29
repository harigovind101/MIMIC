import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useApp } from '../context/useApp'
import { startFoleyLoop, stopFoleyLoop } from '../utils/soundSynth'
import AppShell from '../components/AppShell'
import ProjectThumb from '../components/ProjectThumb'
import SoundWaveform from '../components/SoundWaveform'
import { EmptyState } from '../components/ui/Primitives'
import {
  IconAlertCircle,
  IconCheck,
  IconCopy,
  IconDownload,
  IconPause,
  IconPlay,
  IconReset,
  IconSliders,
  IconUploadCloud,
  IconVolume,
  IconWaveform,
} from '../components/Icons'
import './Result.css'

const STRATEGY_LABELS = {
  single_cohesive_event: 'Single Cohesive Event',
  multi_event_timeline: 'Multi-Event Timeline',
  ambience_plus_foreground_events: 'Ambience + Foreground Events',
  single_clip_fallback: 'Single Clip',
  static_or_idle_ambience: 'Static / Ambient Scene',
}

function formatTimeShort(sec) {
  const num = Math.max(0, Number(sec) || 0)
  if (num < 60) return `${num.toFixed(1)}s`
  const m = Math.floor(num / 60)
  const s = (num % 60).toFixed(1).padStart(4, '0')
  return `${m}:${s}`
}

export default function Result() {
  const location = useLocation()
  const navigate = useNavigate()
  const { settings, showToast } = useApp()

  const result = location.state
  const videoRef = useRef(null)
  const stemAudioRef = useRef(null)

  const [isPlaying, setIsPlaying] = useState(false)
  const [videoTime, setVideoTime] = useState(0)
  const [videoDuration, setVideoDuration] = useState(0)
  const [demoTime, setDemoTime] = useState(0)
  const [playingStemKey, setPlayingStemKey] = useState(null)
  const [showRawPrompts, setShowRawPrompts] = useState(false)
  const demoDuration = 8

  const apiBase = (settings?.apiUrl || 'http://127.0.0.1:8000').replace(/\/$/, '')
  const hasRealBackendOutput = Boolean(result?.output_video)
  const videoUrl = hasRealBackendOutput
    ? `${apiBase}${result.output_video}`
    : result?.localPreviewUrl || null
  const foleyPreset = result?.theme || result?.preset || 'walking'

  // Unify fields whether arriving straight from /process or opened from saved Postgres projects
  const analysisMeta = useMemo(
    () => result?.analysis_metadata || result?.project?.analysis_metadata || {},
    [result]
  )
  const eventTimeline = useMemo(() => {
    if (Array.isArray(result?.event_timeline) && result.event_timeline.length > 0) {
      return result.event_timeline
    }
    if (Array.isArray(result?.project?.event_timeline) && result.project.event_timeline.length > 0) {
      return result.project.event_timeline
    }
    return []
  }, [result])

  const topPredictions = result?.top_predictions || analysisMeta?.top_predictions || []
  const detectedObjects = result?.detected_objects || analysisMeta?.detected_objects || []
  const visualContext = useMemo(
    () => result?.visual_context || analysisMeta?.visual_context || {},
    [result, analysisMeta]
  )
  const uncertainty = result?.uncertainty || analysisMeta?.uncertainty || {}
  const promptDetails = result?.prompt_details || analysisMeta?.prompt_details || {}
  const idleGaps = result?.idle_gaps || analysisMeta?.idle_gaps || []
  const syncMetadata = useMemo(
    () => result?.sync_metadata || analysisMeta?.sync_metadata || {},
    [result, analysisMeta]
  )
  const generatedAudioPath = result?.generated_audio || analysisMeta?.generated_audio_url || null
  const generatedAudioUrl = generatedAudioPath ? `${apiBase}${generatedAudioPath}` : null
  const timelineStrategy = result?.timeline_strategy || analysisMeta?.timeline_strategy || ''
  const mixedAudioPeaks = syncMetadata?.mixed_audio_stats?.peaks || null

  const originalAudioLabel = useMemo(() => {
    if (syncMetadata.original_audio_preserved) {
      return syncMetadata.original_audio_max_db != null
        ? `Preserved & blended (${syncMetadata.original_audio_max_db} dB source)`
        : 'Preserved & blended'
    }
    if (syncMetadata.original_audio_detected === false) {
      return 'Source had no audio stream'
    }
    if (syncMetadata.original_audio_detected && syncMetadata.original_audio_meaningful === false) {
      return 'Silent source audio track'
    }
    if (syncMetadata.original_audio_detected) {
      return 'Muted (Foley-only mix)'
    }
    return null
  }, [syncMetadata])

  const totalTimelineDuration = useMemo(() => {
    if (videoDuration > 0) return videoDuration
    if (Number(syncMetadata?.output_duration) > 0) return Number(syncMetadata.output_duration)
    if (Number(visualContext?.duration_seconds) > 0) return Number(visualContext.duration_seconds)
    if (eventTimeline.length > 0) {
      return Math.max(...eventTimeline.map((e) => Number(e.end_time) || 0), 1)
    }
    return demoDuration
  }, [videoDuration, syncMetadata, visualContext, eventTimeline])

  useEffect(() => {
    return () => {
      stopFoleyLoop()
      if (stemAudioRef.current) {
        stemAudioRef.current.pause()
        stemAudioRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    if (!isPlaying || videoUrl) return
    const timer = setInterval(() => {
      setDemoTime((prev) => {
        const next = prev + 0.08
        return next >= demoDuration ? 0 : +next.toFixed(2)
      })
    }, 80)
    return () => clearInterval(timer)
  }, [isPlaying, videoUrl])

  if (!result) {
    return (
      <AppShell
        pageTitle="Foley Result"
        subtitle="Process a video to inspect detected events and generated Foley sound."
      >
        <div className="result-empty-wrap anim-up">
          <EmptyState
            icon={<IconUploadCloud size={26} />}
            title="No processed video loaded"
            description="Upload a video clip or open any completed project from Dashboard or My Projects to inspect results."
            actions={
              <>
                <Link to="/upload" className="btn-glow">Upload Video</Link>
                <Link to="/dashboard" className="btn-glass">Back to Dashboard</Link>
              </>
            }
          />
        </div>
      </AppShell>
    )
  }

  function stopStemAudio() {
    if (stemAudioRef.current) {
      stemAudioRef.current.pause()
      stemAudioRef.current = null
    }
    setPlayingStemKey(null)
  }

  function toggleStemAudio(stemKey, relativeUrl) {
    if (!relativeUrl) return
    if (playingStemKey === stemKey) {
      stopStemAudio()
      return
    }
    stopStemAudio()
    if (videoRef.current && !videoRef.current.paused) {
      videoRef.current.pause()
    }
    const audio = new Audio(`${apiBase}${relativeUrl}`)
    stemAudioRef.current = audio
    setPlayingStemKey(stemKey)
    audio.onended = () => setPlayingStemKey(null)
    audio.onerror = () => {
      setPlayingStemKey(null)
      showToast('Could not load event Foley stem.', 'error')
    }
    audio.play().catch(() => {
      setPlayingStemKey(null)
    })
  }

  function toggleDemoPlay() {
    if (videoRef.current) {
      if (videoRef.current.paused) {
        stopStemAudio()
        videoRef.current.play()
        setIsPlaying(true)
        if (!hasRealBackendOutput) {
          startFoleyLoop(foleyPreset, { volume: 0.85 })
        }
      } else {
        videoRef.current.pause()
        setIsPlaying(false)
        stopFoleyLoop()
      }
      return
    }

    const next = !isPlaying
    setIsPlaying(next)
    if (next) {
      startFoleyLoop(foleyPreset, { volume: 0.85 })
    } else {
      stopFoleyLoop()
    }
  }

  function seekVideoTo(targetSec) {
    if (!videoRef.current || !totalTimelineDuration) return
    const clamped = Math.max(0, Math.min(totalTimelineDuration, Number(targetSec) || 0))
    videoRef.current.currentTime = clamped
    setVideoTime(clamped)
    if (videoRef.current.paused) {
      stopStemAudio()
      videoRef.current.play().catch(() => {})
    }
  }

  function handleWaveSeek(ratio) {
    if (videoRef.current && videoUrl) {
      seekVideoTo(ratio * totalTimelineDuration)
    } else if (!videoUrl) {
      setDemoTime(+(ratio * demoDuration).toFixed(2))
    }
  }

  function handleCopyPrompt() {
    const text = result.foley_prompt || ''
    if (!text) return
    if (navigator.clipboard) {
      navigator.clipboard.writeText(text).catch(() => {})
    }
    showToast('Foley prompt copied to clipboard!', 'success')
  }

  function formatSec(sec) {
    const s = Math.floor(sec)
    return `0:${s < 10 ? '0' : ''}${s}`
  }

  const liveProgress = videoUrl
    ? totalTimelineDuration > 0
      ? Math.min(1, videoTime / totalTimelineDuration)
      : 0
    : demoTime / demoDuration

  const activeEventsCount = eventTimeline.filter((e) => e.requires_generation !== false).length
  const uncLevel = String(uncertainty?.level || 'low').toLowerCase()
  const hasAnalysisDetails =
    eventTimeline.length > 0 || topPredictions.length > 0 || detectedObjects.length > 0

  return (
    <AppShell
      pageTitle={result.title || 'Foley Result'}
      subtitle="Review detected events, synchronized audio, and acoustic telemetry before opening Edit Studio."
    >
      <div className="result-shell-card glass-panel anim-up">
        <div className="result-status-head">
          <div className="result-status-title-group">
            <div className="result-check-circle">
              <IconCheck size={22} />
            </div>
            <div>
              <h2>
                {hasRealBackendOutput ? 'Processing Complete' : 'Demo Preview Ready'}
              </h2>
              <p>
                {hasRealBackendOutput
                  ? 'Event-analyzed Foley audio synthesized and aligned to video timestamps.'
                  : 'Previewing local demo synthesizer playback.'}
              </p>
            </div>
          </div>

          <div className="result-status-pills">
            <span className="status-chip is-ok">
              {result.status === 'failed' ? 'Failed' : 'Completed'}
            </span>
            {timelineStrategy && (
              <span className="status-chip is-accent">
                {STRATEGY_LABELS[timelineStrategy] || timelineStrategy}
              </span>
            )}
            {result.processing_seconds != null && (
              <span className="status-chip">
                {Number(result.processing_seconds).toFixed(1)}s total
              </span>
            )}
            {syncMetadata?.quality_validation_passed && (
              <span className="status-chip is-emerald">
                Audio Validated • Δ{syncMetadata.duration_delta_ms ?? 0}ms
              </span>
            )}
            {syncMetadata?.original_audio_preserved && (
              <span className="status-chip is-indigo">
                Original Audio Preserved
              </span>
            )}
          </div>
        </div>

        <div className="result-split">
          <div className="result-left">
            <div className="result-player-box">
              {videoUrl ? (
                <video
                  ref={videoRef}
                  src={videoUrl}
                  controls
                  onLoadedMetadata={(e) => {
                    if (e.currentTarget.duration && Number.isFinite(e.currentTarget.duration)) {
                      setVideoDuration(e.currentTarget.duration)
                    }
                  }}
                  onTimeUpdate={(e) => {
                    setVideoTime(e.currentTarget.currentTime || 0)
                  }}
                  onPlay={() => {
                    stopStemAudio()
                    setIsPlaying(true)
                    if (!hasRealBackendOutput) {
                      startFoleyLoop(foleyPreset, { volume: 0.85 })
                    }
                  }}
                  onPause={() => {
                    setIsPlaying(false)
                    stopFoleyLoop()
                  }}
                  onEnded={() => {
                    setIsPlaying(false)
                    stopFoleyLoop()
                  }}
                />
              ) : (
                <div className="result-demo-stage" onClick={toggleDemoPlay}>
                  <ProjectThumb
                    theme={result.theme || 'soccer'}
                    playing={isPlaying}
                    showPlay={false}
                  />
                  <button
                    type="button"
                    className="demo-center-play"
                    aria-label={isPlaying ? 'Pause video & Foley sound' : 'Play video & Foley sound'}
                  >
                    {isPlaying ? <IconPause size={22} /> : <IconPlay size={22} />}
                  </button>
                  <div className="demo-stage-bar">
                    <span className="demo-pill-tag">
                      {isPlaying ? 'Playing Video + Foley' : 'Paused'} • {formatSec(demoTime)} / 0:08
                    </span>
                    <div className="demo-progress-track">
                      <div
                        className="demo-progress-fill"
                        style={{ width: `${(demoTime / demoDuration) * 100}%` }}
                      />
                    </div>
                  </div>
                </div>
              )}
            </div>

            <div className="result-player-controls">
              <button
                type="button"
                className="result-ctrl-play"
                onClick={toggleDemoPlay}
              >
                {isPlaying ? <IconPause size={14} /> : <IconPlay size={14} />}
                <span>{isPlaying ? 'Pause' : 'Play'}</span>
              </button>

              {videoUrl && (
                <>
                  <button
                    type="button"
                    className="result-ctrl-btn"
                    onClick={() => seekVideoTo(Math.max(0, videoTime - 1))}
                    title="Jump back 1 second"
                  >
                    -1s
                  </button>
                  <button
                    type="button"
                    className="result-ctrl-btn"
                    onClick={() => seekVideoTo(Math.min(totalTimelineDuration, videoTime + 1))}
                    title="Jump forward 1 second"
                  >
                    +1s
                  </button>
                  <button
                    type="button"
                    className="result-ctrl-btn"
                    onClick={() => seekVideoTo(0)}
                    title="Restart video"
                  >
                    <IconReset size={13} /> Restart
                  </button>
                </>
              )}

              <span className="result-ctrl-timecode">
                {formatTimeShort(videoUrl ? videoTime : demoTime)} / {formatTimeShort(totalTimelineDuration)}
              </span>
            </div>

            <div className="result-waveform-box glass-panel">
              <div className="waveform-meta-row">
                <span className="meta-label-inline">
                  <IconWaveform size={13} />{' '}
                  {mixedAudioPeaks ? 'Mixed Output Audio Waveform' : 'Audio Envelope Preview'}
                </span>
                <span className="wave-timecode">
                  {formatTimeShort(videoUrl ? videoTime : demoTime)} / {formatTimeShort(totalTimelineDuration)}
                </span>
              </div>
              <SoundWaveform
                bars={64}
                peaks={mixedAudioPeaks}
                height={64}
                active={isPlaying}
                progress={liveProgress}
                onSeek={handleWaveSeek}
              />

              {eventTimeline.length > 0 && (
                <div className="event-strip-wrap">
                  <div className="event-strip-track" title="Click any event block to seek video">
                    <div
                      className="event-strip-playhead"
                      style={{ left: `${liveProgress * 100}%` }}
                    />
                    {eventTimeline.map((ev) => {
                      const s = Number(ev.start_time) || 0
                      const e = Math.max(s + 0.1, Number(ev.end_time) || s + 0.5)
                      const leftPct = Math.min(99, (s / Math.max(0.1, totalTimelineDuration)) * 100)
                      const widthPct = Math.max(2, Math.min(100 - leftPct, ((e - s) / Math.max(0.1, totalTimelineDuration)) * 100))
                      const isActiveNow = videoTime >= s && videoTime <= e
                      const roleClass =
                        ev.requires_generation === false
                          ? 'is-skipped'
                          : ev.role === 'ambience'
                            ? 'is-ambience'
                            : 'is-foreground'
                      return (
                        <button
                          key={ev.event_id}
                          type="button"
                          className={`event-strip-block ${roleClass} ${isActiveNow ? 'is-now' : ''}`}
                          style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                          onClick={() => seekVideoTo(s)}
                          title={`${ev.event_id}: ${ev.action} (${s.toFixed(2)}s - ${e.toFixed(2)}s)`}
                        >
                          <span>{ev.action}</span>
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="result-right">
            <div className="result-meta-card glass-panel">
              <div className="meta-block">
                <div className="meta-header-line">
                  <span className="meta-label">Primary Detected Action</span>
                  {result.event_mode && (
                    <span className="mode-badge">{result.event_mode}</span>
                  )}
                </div>
                <strong className="meta-action-val">{result.action || 'Action Detected'}</strong>

                {uncertainty?.level && (
                  <div className={`uncertainty-pill is-${uncLevel}`}>
                    <IconAlertCircle size={13} />
                    <span>
                      {uncLevel === 'low'
                        ? 'High prediction certainty'
                        : uncLevel === 'moderate'
                          ? 'Moderate certainty — grounded cues active'
                          : 'High uncertainty — conservative ambient guard applied'}
                    </span>
                  </div>
                )}
              </div>

              <div className="meta-block">
                <span className="meta-label">Confidence</span>
                <div className="meta-conf-row">
                  <strong className="meta-conf-val">{result.confidence ?? 90}%</strong>
                  {activeEventsCount > 1 && (
                    <span className="events-count-note">
                      {activeEventsCount} Foley events synced
                    </span>
                  )}
                </div>
                <div className="conf-bar-track">
                  <div
                    className="conf-bar-fill"
                    style={{ width: `${Math.min(100, Number(result.confidence) || 90)}%` }}
                  />
                </div>
              </div>

              <div className="meta-block">
                <div className="meta-prompt-head">
                  <span className="meta-label">
                    Generated Foley Prompt
                    {promptDetails?.strategy && (
                      <em className="prompt-strategy-tag"> • {promptDetails.strategy.replace(/_/g, ' ')}</em>
                    )}
                  </span>
                  {result.foley_prompt && (
                    <button
                      type="button"
                      className="copy-prompt-btn"
                      onClick={handleCopyPrompt}
                      title="Copy prompt"
                    >
                      <IconCopy size={13} /> Copy
                    </button>
                  )}
                </div>
                <p className="meta-prompt-val">
                  {result.foley_prompt || 'Synchronized realistic Foley sound effects.'}
                </p>
              </div>
            </div>

            <div className="result-action-buttons">
              {videoUrl ? (
                <a
                  href={videoUrl}
                  download={`${result.title || 'mimic-foley'}.mp4`}
                  className="btn-glow result-dl-btn"
                >
                  <IconDownload size={16} /> Download Final Video
                </a>
              ) : (
                <button
                  type="button"
                  className="btn-glow result-dl-btn"
                  onClick={() =>
                    showToast('Demo preview active. Upload a video with backend running to download MP4.', 'info')
                  }
                >
                  <IconDownload size={16} /> Download Video
                </button>
              )}

              <div className="result-secondary-row">
                <button
                  type="button"
                  className="btn-glass result-edit-btn"
                  onClick={() => {
                    stopFoleyLoop()
                    stopStemAudio()
                    navigate('/studio', { state: result })
                  }}
                >
                  <IconSliders size={16} /> Edit in Studio
                </button>

                {generatedAudioUrl && (
                  <a
                    href={generatedAudioUrl}
                    download={`${result.title || 'mimic-foley'}_audio.wav`}
                    className="btn-glass result-wav-btn"
                    title="Download synchronized master audio WAV"
                  >
                    <IconVolume size={15} /> WAV
                  </a>
                )}
              </div>

              <Link to="/upload" className="result-another-link">
                + Create Another Project
              </Link>
            </div>
          </div>
        </div>

        {hasAnalysisDetails && (
          <div className="result-ai-grid">
            <section className="ai-panel glass-panel">
              <div className="ai-panel-head">
                <div>
                  <h2>Event Timeline & Generated Foley Breakdown</h2>
                  <p>
                    {eventTimeline.length > 0
                      ? `${eventTimeline.length} detected timeline segment${eventTimeline.length > 1 ? 's' : ''} aligned by visual action & motion peaks.`
                      : 'Event breakdown unavailable for older saved clip.'}
                  </p>
                </div>
                {eventTimeline.some((e) => e.raw_audio_url) && (
                  <button
                    type="button"
                    className="copy-prompt-btn"
                    onClick={() => setShowRawPrompts((v) => !v)}
                  >
                    {showRawPrompts ? 'Hide Tech Metrics' : 'Show Tech Metrics'}
                  </button>
                )}
              </div>

              {idleGaps.length > 0 && (
                <div className="idle-gaps-banner">
                  <strong>Quiet Pause Intervals Detected:</strong>{' '}
                  {idleGaps.map((g, i) => (
                    <span key={i} className="gap-chip">
                      {Number(g.start_time).toFixed(2)}s–{Number(g.end_time).toFixed(2)}s ({Number(g.duration).toFixed(1)}s pause)
                    </span>
                  ))}
                </div>
              )}

              <div className="event-cards-list">
                {eventTimeline.map((ev) => {
                  const s = Number(ev.start_time) || 0
                  const e = Number(ev.end_time) || s
                  const isActiveNow = videoTime >= s && videoTime <= e
                  const isSkipped = ev.requires_generation === false
                  const stemKey = `${ev.event_id}-synced`
                  const rawKey = `${ev.event_id}-raw`
                  const cond = ev.conditioning || {}
                  const rq = ev.raw_quality || {}

                  return (
                    <div
                      key={ev.event_id}
                      className={`event-detail-card ${isActiveNow ? 'is-playing-now' : ''} ${isSkipped ? 'is-skipped-card' : ''}`}
                    >
                      <div className="event-card-top">
                        <div className="event-id-row">
                          <button
                            type="button"
                            className="event-time-badge"
                            onClick={() => seekVideoTo(s)}
                            title="Jump video to this event"
                          >
                            {s.toFixed(2)}s → {e.toFixed(2)}s ({(Number(ev.duration) || e - s).toFixed(2)}s)
                          </button>
                          <strong className="event-action-title">{ev.action}</strong>
                          <span className={`event-role-tag role-${ev.role || 'primary'}`}>
                            {ev.role || 'primary'} • {ev.event_mode}
                          </span>
                          {ev.audio_reused_from && (
                            <span className="event-reuse-tag">Reused from {ev.audio_reused_from}</span>
                          )}
                          {isSkipped && (
                            <span className="event-skip-tag">Skipped low-confidence Foley</span>
                          )}
                        </div>
                        <span className="event-conf-pct">
                          {Math.round((Number(ev.confidence) || 0) * 100)}%
                        </span>
                      </div>

                      <p className="event-prompt-text">{ev.foley_prompt}</p>

                      <div className="event-card-footer">
                        <div className="event-cues-row">
                          {Array.isArray(ev.objects) && ev.objects.length > 0 && (
                            <span className="event-meta-chip">
                              Objects: {ev.objects.join(', ')}
                            </span>
                          )}
                          {Array.isArray(ev.onset_times) && ev.onset_times.length > 0 && (
                            <span className="event-meta-chip">
                              {ev.onset_times.length} onset peaks ({ev.onset_times.slice(0, 4).map((t) => `${Number(t).toFixed(2)}s`).join(', ')}{ev.onset_times.length > 4 ? '…' : ''})
                            </span>
                          )}
                          {ev.sync_status && (
                            <span className="event-meta-chip">{ev.sync_status.replace(/_/g, ' ')}</span>
                          )}
                        </div>

                        {!isSkipped && (ev.audio_url || ev.raw_audio_url) && (
                          <div className="event-audition-btns">
                            {ev.audio_url && (
                              <button
                                type="button"
                                className={`stem-play-btn ${playingStemKey === stemKey ? 'is-playing' : ''}`}
                                onClick={() => toggleStemAudio(stemKey, ev.audio_url)}
                              >
                                {playingStemKey === stemKey ? <IconPause size={12} /> : <IconPlay size={12} />}
                                {playingStemKey === stemKey ? 'Stop' : 'Preview Foley'}
                              </button>
                            )}
                            {ev.raw_audio_url && (
                              <button
                                type="button"
                                className={`stem-play-btn is-subtle ${playingStemKey === rawKey ? 'is-playing' : ''}`}
                                onClick={() => toggleStemAudio(rawKey, ev.raw_audio_url)}
                                title="Listen to untouched raw FoleyCrafter neural output"
                              >
                                {playingStemKey === rawKey ? <IconPause size={12} /> : <IconPlay size={12} />}
                                Raw Stem
                              </button>
                            )}
                          </div>
                        )}
                      </div>

                      {showRawPrompts && !isSkipped && cond.profile && (
                        <div className="event-tech-strip">
                          <span>Profile: {cond.profile}</span>
                          <span>Semantic: {cond.semantic_scale}</span>
                          <span>ControlNet: {cond.controlnet_scale}</span>
                          <span>CFG: {cond.guidance_scale}</span>
                          <span>Steps: {cond.steps}</span>
                          {rq.rms_db != null && <span>Raw RMS: {rq.rms_db} dB</span>}
                          {rq.spectral_flatness != null && <span>Flatness: {rq.spectral_flatness}</span>}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </section>

            <section className="ai-panel glass-panel">
              <div className="ai-panel-head">
                <div>
                  <h2>Visual Context & Telemetry</h2>
                  <p>Multi-window R3D-18, YOLOv8n & FFmpeg sync inspection.</p>
                </div>
              </div>

              {topPredictions.length > 0 && (
                <div className="context-subblock">
                  <h3>Top Action Hypotheses</h3>
                  <div className="top-preds-list">
                    {topPredictions.slice(0, 5).map((tp, idx) => {
                      const pct = Math.round((Number(tp.confidence) || 0) * 1000) / 10
                      return (
                        <div key={`${tp.label}-${idx}`} className="top-pred-row">
                          <div className="top-pred-label">
                            <span>{tp.label}</span>
                            <strong>{pct.toFixed(1)}%</strong>
                          </div>
                          <div className="top-pred-bar">
                            <div style={{ width: `${Math.min(100, pct)}%` }} />
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </div>
              )}

              {detectedObjects.length > 0 && (
                <div className="context-subblock">
                  <h3>Tracked Objects & Motion</h3>
                  <div className="object-tags-wrap">
                    {detectedObjects.map((obj, idx) => (
                      <span key={`${obj.label}-${idx}`} className="obj-state-tag">
                        <strong>{obj.label}</strong>{' · '}
                        <small>{obj.motion_state} • {Math.round((Number(obj.max_conf) || 0) * 100)}%</small>
                      </span>
                    ))}
                  </div>
                </div>
              )}

              <div className="context-subblock">
                <h3>Motion & Synchronization Metrics</h3>
                <div className="telemetry-kv-grid">
                  {visualContext.motion_intensity && (
                    <div className="telemetry-kv">
                      <span>Motion Intensity</span>
                      <strong>{visualContext.motion_intensity}</strong>
                    </div>
                  )}
                  {visualContext.camera_motion && (
                    <div className="telemetry-kv">
                      <span>Camera Motion</span>
                      <strong>{String(visualContext.camera_motion).replace(/_/g, ' ')}</strong>
                    </div>
                  )}
                  {Number(visualContext.cadence_hz) > 0 && (
                    <div className="telemetry-kv">
                      <span>Stride Cadence</span>
                      <strong>{Number(visualContext.cadence_hz).toFixed(2)} Hz</strong>
                    </div>
                  )}
                  {syncMetadata.resolution && (
                    <div className="telemetry-kv">
                      <span>Video Stream</span>
                      <strong>{syncMetadata.resolution} @ {syncMetadata.output_fps}fps</strong>
                    </div>
                  )}
                  {syncMetadata.mixed_audio_stats?.max_volume_db != null && (
                    <div className="telemetry-kv">
                      <span>Audio Peak / Crest</span>
                      <strong>{syncMetadata.mixed_audio_stats.max_volume_db} dB / {syncMetadata.mixed_audio_stats.crest_db} dB</strong>
                    </div>
                  )}
                  {analysisMeta.vram_peak_mb != null && (
                    <div className="telemetry-kv">
                      <span>GPU Peak VRAM</span>
                      <strong>{analysisMeta.vram_peak_mb} MiB</strong>
                    </div>
                  )}
                  {originalAudioLabel && (
                    <div className="telemetry-kv telemetry-kv-wide">
                      <span>Original Video Audio</span>
                      <strong>{originalAudioLabel}</strong>
                    </div>
                  )}
                </div>
              </div>
            </section>
          </div>
        )}
      </div>
    </AppShell>
  )
}
