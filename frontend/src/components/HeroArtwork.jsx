import { useEffect, useState } from 'react'
import { startFoleyLoop, stopFoleyLoop } from '../utils/soundSynth'
import { IconCheck, IconPause, IconPlay, IconWaveform } from './Icons'
import ProjectThumb from './ProjectThumb'
import SoundWaveform from './SoundWaveform'
import './HeroArtwork.css'

const HERO_SCENES = [
  {
    id: 'walking',
    label: 'Walking',
    action: 'Walking on Pavement',
    conf: '94.2% sync',
    duration: '00:08',
    variant: 'purple',
    markers: [14, 34, 54, 74, 90],
  },
  {
    id: 'soccer',
    label: 'Soccer Kick',
    action: 'Kicking Soccer Ball',
    conf: '88.6% sync',
    duration: '00:08',
    variant: 'cyan',
    markers: [18, 72],
  },
  {
    id: 'door',
    label: 'Door Open',
    action: 'Opening Wooden Door',
    conf: '89.4% sync',
    duration: '00:06',
    variant: 'emerald',
    markers: [12, 48, 86],
  },
  {
    id: 'rain',
    label: 'Rain Street',
    action: 'Rainfall Street',
    conf: '96.1% sync',
    duration: '00:10',
    variant: 'blue',
    markers: [22, 45, 68, 88],
  },
]

export default function HeroArtwork({ onPlayDemo }) {
  const [isPlaying, setIsPlaying] = useState(true)
  const [soundArmed, setSoundArmed] = useState(false)
  const [scene, setScene] = useState(HERO_SCENES[0])

  useEffect(() => {
    return () => {
      stopFoleyLoop()
    }
  }, [])

  function handleToggleCanvas(e) {
    e.stopPropagation()
    const next = !(isPlaying && soundArmed)
    setIsPlaying(next)
    setSoundArmed(next)
    if (next) {
      startFoleyLoop(scene.id, { volume: 0.72 })
    } else {
      stopFoleyLoop()
    }
  }

  function handleSelectScene(nextScene, e) {
    e.stopPropagation()
    setScene(nextScene)
    setIsPlaying(true)
    setSoundArmed(true)
    startFoleyLoop(nextScene.id, { volume: 0.72 })
  }

  return (
    <div className="hero-preview-stage">
      <div className="hero-studio-card">
        <div className="studio-card-topbar">
          <div className="studio-card-label">
            <IconWaveform size={14} />
            <span>MIMIC Foley Chamber</span>
          </div>
          <button
            type="button"
            className="studio-status-chip studio-demo-link"
            onClick={() => {
              stopFoleyLoop()
              onPlayDemo()
            }}
            title="Open Demo Preview"
          >
            <span className="status-dot" /> {isPlaying ? 'Live Preview' : 'Paused'}
          </button>
        </div>

        <div className="hero-scene-tabs" onClick={(e) => e.stopPropagation()}>
          {HERO_SCENES.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`hero-scene-tab ${scene.id === item.id ? 'is-active' : ''}`}
              onClick={(e) => handleSelectScene(item, e)}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="studio-video-canvas" onClick={handleToggleCanvas}>
          <ProjectThumb theme={scene.id} playing={isPlaying} showPlay={false} />

          <button
            type="button"
            className="studio-play-trigger"
            onClick={handleToggleCanvas}
            aria-label={isPlaying && soundArmed ? 'Pause audio preview' : 'Play synchronized Foley'}
          >
            {isPlaying && soundArmed ? <IconPause size={17} /> : <IconPlay size={18} />}
          </button>

          <div className="canvas-overlay-meta">
            <span className="overlay-tag">Action: {scene.action}</span>
            <span className="overlay-conf">{scene.conf}</span>
          </div>
        </div>

        <div className="studio-card-wave">
          <div className="onset-markers-track" aria-hidden="true">
            {scene.markers.map((pct) => (
              <span
                key={`${scene.id}-${pct}`}
                className={`onset-marker-tick ${isPlaying ? 'is-live' : ''}`}
                style={{ left: `${pct}%` }}
              />
            ))}
          </div>
          <SoundWaveform
            bars={38}
            height={48}
            active={isPlaying}
            colorVariant={scene.variant}
          />
        </div>

        <div className="studio-card-footer">
          <div className="footer-sync-info">
            <span className="sync-check">
              <IconCheck size={13} />
            </span>
            <div>
              <strong>Timestamp-Locked Audio Mix</strong>
              <small>48kHz stereo output aligned to visual action events</small>
            </div>
          </div>
          <span className="duration-tag">{scene.duration}</span>
        </div>
      </div>
    </div>
  )
}
