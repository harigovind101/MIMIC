import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  playInteractiveFoleyHit,
  startFoleyLoop,
  stopFoleyLoop,
  updateFoleyLoopVolume,
} from '../utils/soundSynth'
import ProjectThumb from './ProjectThumb'
import SoundWaveform from './SoundWaveform'
import { IconArrowRight, IconMute, IconPause, IconPlay, IconSliders, IconVolume } from './Icons'
import './InteractiveComparisonStage.css'

const COMPARE_SCENES = [
  {
    id: 'walking',
    label: 'Walking',
    action: 'Walking on Pavement',
    confidence: '94.2%',
    prompt: 'crisp footsteps on asphalt road with steady shoe grit',
    hitKey: 'footstep',
    onsets: [
      { label: '0.55s Heel Strike', t: '0.55s' },
      { label: '1.10s Stride Step', t: '1.10s' },
      { label: '1.65s Pavement Grit', t: '1.65s' },
    ],
  },
  {
    id: 'soccer',
    label: 'Soccer Kick',
    action: 'Kicking Soccer Ball',
    confidence: '88.6%',
    prompt: 'leather soccer ball kick impact on grass turf bounce',
    hitKey: 'kick',
    onsets: [
      { label: '0.32s Leather Strike', t: '0.32s' },
      { label: '1.30s Turf Bounce', t: '1.30s' },
      { label: '1.75s Grass Slide', t: '1.75s' },
    ],
  },
  {
    id: 'door',
    label: 'Door Open',
    action: 'Opening Wooden Door',
    confidence: '89.4%',
    prompt: 'wooden door latch click followed by slow hinge creak',
    hitKey: 'door',
    onsets: [
      { label: '0.24s Metal Latch', t: '0.24s' },
      { label: '0.65s Hinge Creak', t: '0.65s' },
      { label: '3.92s Door Shut', t: '3.92s' },
    ],
  },
  {
    id: 'car',
    label: 'Car Pass',
    action: 'City Car Drive',
    confidence: '91.6%',
    prompt: 'smooth car engine hum with tire roll on asphalt',
    hitKey: 'car',
    onsets: [
      { label: '0.15s Engine Purr', t: '0.15s' },
      { label: '1.40s Tire Sweep', t: '1.40s' },
      { label: '2.60s Road Hum', t: '2.60s' },
    ],
  },
  {
    id: 'rain',
    label: 'Rain Street',
    action: 'Rainfall Pavement',
    confidence: '96.1%',
    prompt: 'dense rainfall pattering over urban puddle street',
    hitKey: 'rain',
    onsets: [
      { label: '0.20s Downpour Wash', t: '0.20s' },
      { label: '1.15s Puddle Splatter', t: '1.15s' },
      { label: '2.25s Ambient Rain', t: '2.25s' },
    ],
  },
]

const SURFACES = [
  { key: 'concrete', label: 'Concrete' },
  { key: 'wet', label: 'Wet Asphalt' },
  { key: 'wood', label: 'Wooden Floor' },
  { key: 'grass', label: 'Grass Turf' },
]

export default function InteractiveComparisonStage() {
  const navigate = useNavigate()
  const stageRef = useRef(null)
  const draggingRef = useRef(false)

  const [scene, setScene] = useState(COMPARE_SCENES[0])
  const [surface, setSurface] = useState('concrete')
  const [splitPct, setSplitPct] = useState(56)
  const [playing, setPlaying] = useState(false)
  const [activeOnsetIdx, setActiveOnsetIdx] = useState(null)

  useEffect(() => {
    return () => stopFoleyLoop()
  }, [])

  useEffect(() => {
    function onPointerMove(e) {
      if (!draggingRef.current || !stageRef.current) return
      const rect = stageRef.current.getBoundingClientRect()
      const pct = Math.max(4, Math.min(96, ((e.clientX - rect.left) / Math.max(1, rect.width)) * 100))
      const rounded = Math.round(pct)
      setSplitPct(rounded)
      if (playing) {
        updateFoleyLoopVolume((rounded / 100) * 0.9)
      }
    }

    function onPointerUp() {
      draggingRef.current = false
    }

    window.addEventListener('pointermove', onPointerMove)
    window.addEventListener('pointerup', onPointerUp)
    return () => {
      window.removeEventListener('pointermove', onPointerMove)
      window.removeEventListener('pointerup', onPointerUp)
    }
  }, [playing])

  function handleSelectScene(nextScene) {
    setScene(nextScene)
    setActiveOnsetIdx(null)
    if (playing) {
      startFoleyLoop(nextScene.id, { volume: (splitPct / 100) * 0.9 })
    } else {
      playInteractiveFoleyHit(nextScene.hitKey, surface)
    }
  }

  function handleTogglePlay() {
    const next = !playing
    setPlaying(next)
    if (next) {
      startFoleyLoop(scene.id, { volume: (splitPct / 100) * 0.9 })
    } else {
      stopFoleyLoop()
    }
  }

  function handleTriggerOnset(idx) {
    setActiveOnsetIdx(idx)
    playInteractiveFoleyHit(scene.hitKey, surface)
    setTimeout(() => {
      setActiveOnsetIdx((cur) => (cur === idx ? null : cur))
    }, 450)
  }

  function handleStagePointerDown(e) {
    if (e.button !== 0 || !stageRef.current) return
    draggingRef.current = true
    const rect = stageRef.current.getBoundingClientRect()
    const pct = Math.max(4, Math.min(96, ((e.clientX - rect.left) / Math.max(1, rect.width)) * 100))
    const rounded = Math.round(pct)
    setSplitPct(rounded)
    if (playing) {
      updateFoleyLoopVolume((rounded / 100) * 0.9)
    }
  }

  return (
    <div className="compare-card glass-panel">
      <div className="compare-top-bar">
        <div>
          <span className="section-pill">BEFORE / AFTER AUDIO MIXER</span>
          <h3 className="chrome-display">Drag to Reveal AI-Synchronized Foley</h3>
          <p className="compare-sub">
            Slide right to hear MIMIC morph flat silent frames into physics-matched 48kHz audio.
          </p>
        </div>

        <div className="compare-controls-head">
          <div className="compare-scene-pills" role="tablist" aria-label="Comparison Scenes">
            {COMPARE_SCENES.map((s) => (
              <button
                key={s.id}
                type="button"
                role="tab"
                aria-selected={scene.id === s.id}
                className={`compare-pill-btn ${scene.id === s.id ? 'is-active' : ''}`}
                onClick={() => handleSelectScene(s)}
              >
                {s.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            className={playing ? 'btn-glow compare-play-cta' : 'btn-glass compare-play-cta'}
            onClick={handleTogglePlay}
          >
            {playing ? <IconPause size={14} /> : <IconPlay size={14} />}
            {playing ? 'Pause Mix' : 'Listen Live'}
          </button>
        </div>
      </div>

      {/* Interactive Split-Comparison Stage */}
      <div
        ref={stageRef}
        className="compare-stage"
        onPointerDown={handleStagePointerDown}
        role="slider"
        aria-label="Before and after Foley comparison slider"
        aria-valuemin={4}
        aria-valuemax={96}
        aria-valuenow={splitPct}
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === 'ArrowLeft') setSplitPct((p) => Math.max(4, p - 5))
          if (e.key === 'ArrowRight') setSplitPct((p) => Math.min(96, p + 5))
        }}
      >
        {/* Base Layer: Full MIMIC AI Foley Side */}
        <div className="compare-layer compare-after-layer">
          <ProjectThumb theme={scene.id} playing={playing} showPlay={false} />
          <div className="compare-hud compare-hud-right">
            <span className="hud-tag is-after">
              <IconVolume size={12} /> MIMIC AI FOLEY • {Math.round(splitPct)}% MIX
            </span>
            <span className="hud-conf">{scene.confidence} Sync Lock</span>
          </div>
          <div className="compare-wave-overlay">
            <SoundWaveform
              bars={48}
              height={46}
              active={playing && splitPct > 10}
              volume={Math.max(0.15, splitPct / 100)}
              colorVariant="purple"
            />
          </div>
        </div>

        {/* Clipped Foreground Layer: Silent Kinematic Analysis Side */}
        <div
          className="compare-layer compare-before-layer"
          style={{ clipPath: `inset(0 ${100 - splitPct}% 0 0)` }}
        >
          <ProjectThumb theme={scene.id} playing={playing} showPlay={false} />
          <div className="before-kinematic-grid" aria-hidden="true">
            <div className="kinematic-box">
              <span>TRACKER // MOTION VECTOR</span>
            </div>
          </div>
          <div className="compare-hud compare-hud-left">
            <span className="hud-tag is-before">
              <IconMute size={12} /> SILENT RAW VIDEO
            </span>
            <span className="hud-muted-readout">0 dB Audio Stream</span>
          </div>
          <div className="compare-flat-line" aria-hidden="true" />
        </div>

        {/* Draggable Divider Line & Knob */}
        <div className="compare-divider" style={{ left: `${splitPct}%` }}>
          <div className="compare-divider-knob" aria-hidden="true">
            <span>◀ ▶</span>
          </div>
        </div>
      </div>

      {/* Bottom Interactive Surface & Clickable Onset Pips */}
      <div className="compare-bottom-strip">
        <div className="compare-surface-group">
          <span className="strip-mini-label">Surface Material:</span>
          <div className="surface-chips">
            {SURFACES.map((sf) => (
              <button
                key={sf.key}
                type="button"
                className={`surface-chip ${surface === sf.key ? 'is-active' : ''}`}
                onClick={() => {
                  setSurface(sf.key)
                  playInteractiveFoleyHit(scene.hitKey, sf.key)
                }}
              >
                {sf.label}
              </button>
            ))}
          </div>
        </div>

        <div className="compare-onsets-group">
          <span className="strip-mini-label">Click Onsets:</span>
          <div className="onset-pips">
            {scene.onsets.map((onset, idx) => (
              <button
                key={onset.label}
                type="button"
                className={`onset-pip-btn ${activeOnsetIdx === idx ? 'is-firing' : ''}`}
                onClick={() => handleTriggerOnset(idx)}
              >
                <span className="onset-dot" />
                {onset.label}
              </button>
            ))}
          </div>
        </div>

        <button
          type="button"
          className="btn-glass compare-studio-btn"
          onClick={() => {
            stopFoleyLoop()
            navigate('/studio', {
              state: {
                title: scene.action,
                action: scene.action,
                foley_prompt: scene.prompt,
                theme: scene.id,
              },
            })
          }}
        >
          <IconSliders size={14} /> Open in Studio <IconArrowRight size={13} />
        </button>
      </div>
    </div>
  )
}
