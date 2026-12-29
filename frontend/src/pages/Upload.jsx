import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useApp } from '../context/useApp'
import AppShell from '../components/AppShell'
import SoundWaveform from '../components/SoundWaveform'
import { IndeterminateBar, Spinner, StatusBadge } from '../components/ui/Primitives'
import {
  IconAlertCircle,
  IconArrowRight,
  IconBulb,
  IconCheck,
  IconClose,
  IconPlay,
  IconRefresh,
  IconSparkles,
  IconUploadCloud,
} from '../components/Icons'
import './Upload.css'

const ACCEPTED_TYPES = ['video/mp4', 'video/quicktime', 'video/x-msvideo']
const ACCEPTED_EXTS = ['.mp4', '.mov', '.avi']

function formatElapsed(sec) {
  const s = Math.max(0, Math.floor(sec))
  const m = Math.floor(s / 60)
  const r = String(s % 60).padStart(2, '0')
  return m > 0 ? `${m}m ${r}s` : `${r}s`
}

function formatMb(bytes) {
  return `${((Number(bytes) || 0) / (1024 * 1024)).toFixed(1)} MB`
}

export default function Upload() {
  const navigate = useNavigate()
  const {
    selectedVideo,
    selectVideoFile,
    activeJob,
    startUploadAndProcess,
    startDemoProcess,
    resetActiveJob,
    acknowledgeJob,
    showToast,
  } = useApp()

  const [isDragging, setIsDragging] = useState(false)
  const [showPreviewModal, setShowPreviewModal] = useState(false)
  const [customPrompt, setCustomPrompt] = useState('')
  const [preserveOriginalAudio, setPreserveOriginalAudio] = useState(true)
  const [videoMeta, setVideoMeta] = useState(null)
  const [nowTs, setNowTs] = useState(() => Date.now())
  const fileInputRef = useRef(null)

  const isUploading = activeJob.status === 'uploading'
  const isProcessing = activeJob.status === 'processing'
  const isRunning = isUploading || isProcessing
  const elapsedSec =
    isRunning && activeJob.startedAt
      ? Math.max(0, Math.floor((nowTs - activeJob.startedAt) / 1000))
      : 0

  useEffect(() => {
    if (!isRunning || !activeJob.startedAt) return undefined
    const timer = setInterval(() => {
      setNowTs(Date.now())
    }, 500)
    return () => clearInterval(timer)
  }, [isRunning, activeJob.startedAt])

  // Automatically navigate straight to Result when user remains on /upload upon completion
  useEffect(() => {
    if (activeJob.status === 'completed' && !activeJob.acknowledged && activeJob.resultData) {
      acknowledgeJob()
      navigate('/result', { state: activeJob.resultData })
    }
  }, [activeJob.status, activeJob.acknowledged, activeJob.resultData, acknowledgeJob, navigate])

  function validateAndSetFile(file) {
    if (!file) return
    const lowerName = file.name.toLowerCase()
    const validType =
      ACCEPTED_TYPES.includes(file.type) ||
      ACCEPTED_EXTS.some((ext) => lowerName.endsWith(ext))

    if (!validType) {
      showToast('Please select an MP4, MOV, or AVI video file.', 'error')
      return
    }
    setVideoMeta(null)
    selectVideoFile(file)
    showToast(`Selected "${file.name}"`, 'success')
  }

  function handleVideoChange(event) {
    const file = event.target.files?.[0]
    validateAndSetFile(file)
  }

  function handleDrop(e) {
    e.preventDefault()
    setIsDragging(false)
    const file = e.dataTransfer.files?.[0]
    validateAndSetFile(file)
  }

  function clearVideo() {
    selectVideoFile(null)
    setVideoMeta(null)
    resetActiveJob()
    setShowPreviewModal(false)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  function handleGenerate() {
    if (!selectedVideo) {
      showToast('Please select a video first.', 'error')
      return
    }
    startUploadAndProcess(selectedVideo, customPrompt, preserveOriginalAudio)
  }

  if (isRunning) {
    const stages = [
      {
        title: '1. File Upload',
        detail: isUploading
          ? `Uploading ${formatMb(activeJob.uploadedBytes)} / ${formatMb(activeJob.totalBytes || activeJob.fileSize)} (${activeJob.progress}%)`
          : `Uploaded cleanly (${formatMb(activeJob.fileSize)})`,
        state: isUploading ? 'active' : 'done',
      },
      {
        title: '2. Visual Action & Foley Synthesis',
        detail: isUploading
          ? 'Queued until upload completes'
          : 'Running multi-window R3D-18, YOLOv8n & FoleyCrafter GPU generation',
        state: isProcessing ? 'active' : 'pending',
      },
      {
        title: '3. FFmpeg Timestamp Sync & Mix',
        detail: 'Aligning audio stems, fades, and peak limiting at 48kHz',
        state: 'pending',
      },
    ]

    return (
      <AppShell
        pageTitle="Processing Video"
        subtitle={`${activeJob.fileName || 'Video clip'} • Live pipeline telemetry`}
      >
        <div className="processing-card glass-panel anim-up">
          <div className="processing-head">
            <StatusBadge tone="purple" dot>
              {isUploading ? `Uploading (${activeJob.progress}%)` : `Backend GPU Active • ${formatElapsed(elapsedSec)}`}
            </StatusBadge>
            <h2>
              {isUploading
                ? `Uploading ${activeJob.fileName}...`
                : 'Analysing Actions & Synthesizing Foley Audio'}
            </h2>
            <p>
              {activeJob.statusMessage ||
                'Real backend processing is underway. Progress completes automatically when FFmpeg finishes muxing.'}
            </p>
          </div>

          <div className="progress-meter-card">
            {isUploading ? (
              <>
                <div className="meter-top-row">
                  <span>Transferring source video to backend</span>
                  <strong>{activeJob.progress}%</strong>
                </div>
                <div className="real-progress-track">
                  <div
                    className="real-progress-fill"
                    style={{ width: `${activeJob.progress}%` }}
                  />
                </div>
              </>
            ) : (
              <>
                <div className="meter-top-row">
                  <span className="inline-spin-label">
                    <Spinner size={14} /> Running R3D-18 + YOLOv8n + FoleyCrafter on server GPU...
                  </span>
                  <strong>{formatElapsed(elapsedSec)}</strong>
                </div>
                <IndeterminateBar />
              </>
            )}
          </div>

          <div className="processing-wave">
            <SoundWaveform bars={42} height={46} active />
          </div>

          <div className="pipeline-stages-list">
            {stages.map((st) => (
              <div key={st.title} className={`pipe-stage-item is-${st.state}`}>
                <span className="pipe-stage-icon">
                  {st.state === 'done' ? (
                    <IconCheck size={14} />
                  ) : st.state === 'active' ? (
                    <Spinner size={14} />
                  ) : (
                    <span className="pipe-dot-muted" />
                  )}
                </span>
                <div>
                  <strong>{st.title}</strong>
                  <small>{st.detail}</small>
                </div>
              </div>
            ))}
          </div>

          <div className="processing-bottom">
            <div className="tip-pill">
              <IconBulb size={15} />
              <span>
                You can browse Dashboard or Projects while this runs — your job stays tracked in the top bar.
              </span>
            </div>
          </div>
        </div>
      </AppShell>
    )
  }

  return (
    <AppShell
      pageTitle="Upload Video"
      subtitle="Upload a video clip to detect actions, segment events, and generate synchronized Foley audio."
    >
      <div className="upload-stage glass-panel anim-up">
        {activeJob.status === 'completed' && activeJob.resultData && (
          <div className="job-ready-banner anim-up">
            <div>
              <strong>Previous upload finished: {activeJob.fileName}</strong>
              <span>Your Foley track and multi-event timeline are ready to inspect.</span>
            </div>
            <div className="ready-banner-actions">
              <button
                type="button"
                className="btn-glow"
                onClick={() => navigate('/result', { state: activeJob.resultData })}
              >
                View Result <IconArrowRight size={14} />
              </button>
              <button type="button" className="btn-glass" onClick={resetActiveJob}>
                Dismiss
              </button>
            </div>
          </div>
        )}

        <div
          className={`dropzone ${isDragging ? 'is-dragging' : ''} ${selectedVideo ? 'has-file' : ''}`}
          onDragOver={(e) => {
            e.preventDefault()
            setIsDragging(true)
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') fileInputRef.current?.click()
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".mp4,.mov,.avi,video/mp4,video/quicktime,video/x-msvideo"
            onChange={handleVideoChange}
            hidden
          />
          <div className="dropzone-cloud">
            <IconUploadCloud size={26} />
          </div>
          <h3>{selectedVideo ? 'Drop another video to replace selection' : 'Drag and drop your video here'}</h3>
          <p>or click to browse from your computer</p>
          <span className="dropzone-support">Supports MP4, MOV, AVI • Max 500 MB</span>
        </div>

        {selectedVideo && (
          <div className="selected-file-wrap anim-up">
            <div className="selected-file-row">
              <div className="selected-thumb" onClick={() => setShowPreviewModal((v) => !v)}>
                {selectedVideo.url && (
                  <video
                    src={selectedVideo.url}
                    muted
                    playsInline
                    onLoadedMetadata={(e) => {
                      const v = e.currentTarget
                      setVideoMeta({
                        duration: Number.isFinite(v.duration) ? v.duration : null,
                        width: v.videoWidth || null,
                        height: v.videoHeight || null,
                      })
                    }}
                  />
                )}
                <span className="mini-play"><IconPlay size={11} /></span>
              </div>

              <div className="selected-info">
                <strong title={selectedVideo.name}>{selectedVideo.name}</strong>
                <span>
                  {formatMb(selectedVideo.size)}
                  {videoMeta?.duration ? ` • ${videoMeta.duration.toFixed(1)}s` : ''}
                  {videoMeta?.width ? ` • ${videoMeta.width}×${videoMeta.height}` : ''}
                  {' • Ready'}
                </span>
              </div>

              <button
                type="button"
                className="btn-glass preview-toggle-btn"
                onClick={() => setShowPreviewModal((v) => !v)}
              >
                {showPreviewModal ? 'Hide Video' : 'Preview Video'}
              </button>

              <button
                type="button"
                className="remove-file-btn"
                onClick={clearVideo}
                aria-label="Remove selected file"
              >
                <IconClose size={15} />
              </button>
            </div>

            {showPreviewModal && selectedVideo.url && (
              <div className="inline-video-preview">
                <video src={selectedVideo.url} controls playsInline />
              </div>
            )}
          </div>
        )}

        {/* Always-discoverable Foley Generation Options */}
        <div className="upload-options-panel">
          <div className="prompt-override-row">
            <label htmlFor="custom-foley-prompt">
              Optional sound prompt <span>(leave empty for automatic AI action prompt)</span>
            </label>
            <input
              id="custom-foley-prompt"
              type="text"
              placeholder="e.g. Heavy wooden door creaking open, or leave blank for auto-detection"
              value={customPrompt}
              onChange={(e) => setCustomPrompt(e.target.value)}
            />
          </div>

          <label className="preserve-audio-toggle">
            <input
              type="checkbox"
              checked={preserveOriginalAudio}
              onChange={(e) => setPreserveOriginalAudio(e.target.checked)}
            />
            <span>
              <strong>Preserve &amp; blend original video audio</strong>
              <small>Keeps existing speech, room tone, or ambient audio alongside synthesized Foley when present</small>
            </span>
          </label>
        </div>

        {activeJob.status === 'error' && activeJob.errorMessage && (
          <div className="upload-error-box anim-up" role="alert">
            <div className="error-msg-wrap">
              <IconAlertCircle size={17} />
              <div>
                <strong>Processing failed</strong>
                <p>{activeJob.errorMessage}</p>
              </div>
            </div>
            <div className="error-actions">
              {selectedVideo && (
                <button
                  type="button"
                  className="btn-glow error-retry-btn"
                  onClick={handleGenerate}
                >
                  <IconRefresh size={14} /> Retry Processing
                </button>
              )}
              <button
                type="button"
                className="btn-glass error-demo-btn"
                onClick={() => startDemoProcess(selectedVideo)}
              >
                <IconSparkles size={14} /> View Sample Demo
              </button>
            </div>
          </div>
        )}

        <div className="upload-cta-row">
          <button
            type="button"
            className="btn-glow generate-btn"
            onClick={handleGenerate}
            disabled={!selectedVideo}
          >
            Generate Foley Sound <IconArrowRight size={15} />
          </button>

          {!selectedVideo && (
            <button
              type="button"
              className="btn-glass demo-run-btn"
              onClick={() => startDemoProcess(null)}
            >
              <IconSparkles size={14} /> Open Sample Demo
            </button>
          )}
        </div>
      </div>
    </AppShell>
  )
}
