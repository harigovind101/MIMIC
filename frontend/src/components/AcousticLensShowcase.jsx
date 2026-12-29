import { useEffect, useState } from 'react'
import { startFoleyLoop, stopFoleyLoop } from '../utils/soundSynth'
import ProjectThumb from './ProjectThumb'
import SoundWaveform from './SoundWaveform'
import Tilt3DCard from './Tilt3DCard'
import { IconPause, IconPlay, IconVolume } from './Icons'
import './AcousticLensShowcase.css'

const SCENES = [
  {
    id: 'walking',
    title: 'Walking on Pavement',
    preset: 'walking',
    confidence: '94.2%',
    prompt: 'Steady realistic footsteps on paved street with shoe grit.',
  },
  {
    id: 'soccer',
    title: 'Kicking Soccer Ball',
    preset: 'soccer',
    confidence: '88.6%',
    prompt: 'Crisp leather soccer ball kick on grass with bounce.',
  },
  {
    id: 'rain',
    title: 'Rainfall Street',
    preset: 'rain',
    confidence: '96.1%',
    prompt: 'Dense rainfall pattering across wet urban pavement.',
  },
  {
    id: 'door',
    title: 'Opening Wooden Door',
    preset: 'door',
    confidence: '89.4%',
    prompt: 'Wooden door latch click followed by soft hinge creak.',
  },
  {
    id: 'car',
    title: 'City Car Drive',
    preset: 'car',
    confidence: '91.6%',
    prompt: 'Smooth car engine purr with subtle tire roll on asphalt.',
  },
]

export default function AcousticLensShowcase() {
  const [activeScene, setActiveScene] = useState(SCENES[0])
  const [warping, setWarping] = useState(false)
  const [isPlaying, setIsPlaying] = useState(false)

  useEffect(() => {
    return () => stopFoleyLoop()
  }, [])

  function handleSelectScene(scene) {
    if (scene.id === activeScene.id) {
      const next = !isPlaying
      setIsPlaying(next)
      if (next) startFoleyLoop(scene.preset, { volume: 0.85 })
      else stopFoleyLoop()
      return
    }
    setWarping(true)
    setTimeout(() => {
      setActiveScene(scene)
      setIsPlaying(true)
      startFoleyLoop(scene.preset, { volume: 0.85 })
    }, 180)
    setTimeout(() => {
      setWarping(false)
    }, 560)
  }

  function handleTogglePlay() {
    const next = !isPlaying
    setIsPlaying(next)
    if (next) {
      startFoleyLoop(activeScene.preset, { volume: 0.85 })
    } else {
      stopFoleyLoop()
    }
  }

  return (
    <div className="lens-showcase glass-panel">
      <div className="lens-left">
        <span className="section-pill">SPHERICAL ACOUSTIC LENS</span>
        <h3 className="chrome-display">Audition Live Foley Physics</h3>
        <p>
          Select an action to trigger a 3D acoustic lens morph and hear synchronized Foley sound locked to motion timestamps.
        </p>
        <div className="lens-scene-list">
          {SCENES.map((scene) => {
            const active = activeScene.id === scene.id
            return (
              <button
                key={scene.id}
                type="button"
                className={`lens-scene-btn ${active ? 'is-active' : ''}`}
                onClick={() => handleSelectScene(scene)}
              >
                <IconVolume size={14} />
                <span>{scene.title}</span>
                <small>{scene.confidence}</small>
              </button>
            )
          })}
        </div>
      </div>

      <div className="lens-right">
        <Tilt3DCard className="lens-viewport-card glass-panel" maxTilt={7}>
          <div className="lens-card-top">
            <div>
              <small>Active Foley Scene</small>
              <strong>{activeScene.title}</strong>
            </div>
            <button
              type="button"
              className="btn-glass lens-play-btn"
              onClick={handleTogglePlay}
            >
              {isPlaying ? <IconPause size={14} /> : <IconPlay size={14} />}
              {isPlaying ? 'Pause' : 'Play'}
            </button>
          </div>

          <div
            className={`lens-media-frame ${warping ? 'is-warping' : ''}`}
            onClick={handleTogglePlay}
          >
            <div className="lens-media-distort">
              <ProjectThumb theme={activeScene.id} playing={isPlaying} showPlay={false} />
            </div>
            {warping && <span className="lens-shockwave-ring" aria-hidden="true" />}
          </div>

          <div className="lens-wave-strip">
            <SoundWaveform bars={38} height={54} active={isPlaying} />
          </div>

          <div className="lens-prompt-foot">
            <span>Prompt:</span> {activeScene.prompt}
          </div>
        </Tilt3DCard>
      </div>
    </div>
  )
}
