import { useEffect, useMemo, useRef, useState } from 'react'
import { startFoleyLoop, stopFoleyLoop } from '../utils/soundSynth'
import ProjectThumb from './ProjectThumb'
import SoundWaveform from './SoundWaveform'
import { IconArrowRight, IconPause, IconPlay, IconSliders } from './Icons'
import './CurvedFoleyGallery.css'

const DEFAULT_FOLEY_ITEMS = [
  {
    id: 'fg-walking',
    title: 'Walking on Pavement',
    category: 'motion',
    action: 'Walking',
    confidence: 94.2,
    theme: 'walking',
    preset: 'walking',
    foley_prompt: 'Steady realistic footsteps on asphalt road with crisp shoe taps.',
    tag: 'FOOTSTEPS // 0.55S SYNC',
  },
  {
    id: 'fg-soccer',
    title: 'Kicking Soccer Ball',
    category: 'impacts',
    action: 'Kicking Soccer Ball',
    confidence: 88.58,
    theme: 'soccer',
    preset: 'soccer',
    foley_prompt: 'Leather soccer ball kick on grass field with turf impact bounce.',
    tag: 'IMPACT // 1.80S SYNC',
  },
  {
    id: 'fg-rain',
    title: 'Rainfall Street',
    category: 'ambience',
    action: 'Heavy Rain',
    confidence: 96.1,
    theme: 'rain',
    preset: 'rain',
    foley_prompt: 'Dense rainfall pattering across wet pavement with puddle droplets.',
    tag: 'AMBIENCE // 48KHZ',
  },
  {
    id: 'fg-door',
    title: 'Opening Wooden Door',
    category: 'interiors',
    action: 'Opening Door',
    confidence: 89.4,
    theme: 'door',
    preset: 'door',
    foley_prompt: 'Wooden door latch click followed by slow hinge creak and shut thud.',
    tag: 'INTERIOR // 4.40S SYNC',
  },
  {
    id: 'fg-car',
    title: 'City Car Drive',
    category: 'motion',
    action: 'Driving Sedan',
    confidence: 91.6,
    theme: 'car',
    preset: 'car',
    foley_prompt: 'Low engine hum with smooth tire roll on asphalt roadway.',
    tag: 'VEHICLE // CONTINUOUS',
  },
]

const CATEGORIES = [
  { key: 'all', label: 'ALL FOLEY' },
  { key: 'motion', label: 'MOTION & VEHICLES' },
  { key: 'impacts', label: 'IMPACTS & SPORTS' },
  { key: 'ambience', label: 'WEATHER & AMBIENCE' },
  { key: 'interiors', label: 'DOORS & INTERIORS' },
]

export default function CurvedFoleyGallery({
  items = null,
  showCategories = true,
  onOpenResult = null,
  onOpenStudio = null,
  leftCallout = 'SONIC WORLDS',
  rightCallout = 'IN 3D SPACE',
}) {
  const sourceItems = items && items.length > 0 ? items : DEFAULT_FOLEY_ITEMS
  const [category, setCategory] = useState('all')
  const [activeIndex, setActiveIndex] = useState(Math.floor(sourceItems.length / 2))
  const [playingId, setPlayingId] = useState(null)
  const dragStartX = useRef(null)

  const filtered = useMemo(() => {
    if (!showCategories || category === 'all') return sourceItems
    const matches = sourceItems.filter((item) => item.category === category)
    return matches.length > 0 ? matches : sourceItems
  }, [sourceItems, category, showCategories])

  const safeIndex = Math.min(Math.max(0, activeIndex), Math.max(0, filtered.length - 1))

  useEffect(() => {
    return () => stopFoleyLoop()
  }, [])

  function handleCategoryChange(nextCat) {
    stopFoleyLoop()
    setPlayingId(null)
    setCategory(nextCat)
    setActiveIndex(0)
  }

  function handleSelectCard(idx, item) {
    if (idx !== safeIndex) {
      setActiveIndex(idx)
      return
    }
    if (playingId === item.id) {
      setPlayingId(null)
      stopFoleyLoop()
    } else {
      setPlayingId(item.id)
      startFoleyLoop(item.theme || item.preset || 'walking', { volume: 0.85 })
    }
  }

  function stepCarousel(delta) {
    setActiveIndex((prev) => {
      const len = filtered.length
      if (len === 0) return 0
      return (prev + delta + len) % len
    })
  }

  function handlePointerDown(e) {
    dragStartX.current = e.clientX
  }

  function handlePointerUp(e) {
    if (dragStartX.current === null) return
    const dx = e.clientX - dragStartX.current
    dragStartX.current = null
    if (Math.abs(dx) > 45) {
      stepCarousel(dx < 0 ? 1 : -1)
    }
  }

  return (
    <div className="curved-gallery-section">
      {showCategories && (
        <div className="curved-filter-bar" role="tablist" aria-label="Foley Sound Categories">
          {CATEGORIES.map((cat) => (
            <button
              key={cat.key}
              type="button"
              role="tab"
              aria-selected={category === cat.key}
              className={`curved-cat-pill ${category === cat.key ? 'is-active' : ''}`}
              onClick={() => handleCategoryChange(cat.key)}
            >
              {cat.label}
            </button>
          ))}
        </div>
      )}

      <div
        className="curved-stage-viewport"
        onPointerDown={handlePointerDown}
        onPointerUp={handlePointerUp}
      >
        <div className="curved-stage-track">
          {filtered.map((item, idx) => {
            const offset = idx - safeIndex
            const absOffset = Math.abs(offset)
            const isCenter = offset === 0
            const isPlaying = playingId === item.id

            // Concave cylindrical arc math: outer cards angle inward and sit closer in Z
            const rotateY = Math.max(-18, Math.min(18, offset * -9))
            const translateX = offset * 225
            const translateZ = -absOffset * 34
            const scale = isCenter ? 1.0 : Math.max(0.86, 1 - absOffset * 0.06)
            const opacity = absOffset > 3 ? 0 : Math.max(0.42, 1 - absOffset * 0.18)

            return (
              <article
                key={item.id}
                className={`curved-poster-card glass-panel ${isCenter ? 'is-center' : ''} ${isPlaying ? 'is-playing' : ''}`}
                style={{
                  transform: `translate3d(${translateX}px, 0, ${translateZ}px) rotateY(${rotateY}deg) scale(${scale})`,
                  zIndex: 20 - absOffset,
                  opacity,
                }}
                onClick={() => handleSelectCard(idx, item)}
              >
                <div className="poster-head">
                  <span className="poster-tag">{item.tag || item.action || 'FOLEY CLIP'}</span>
                  <span className="poster-conf">{item.confidence}%</span>
                </div>

                <div className="poster-media">
                  <ProjectThumb
                    theme={item.theme || 'walking'}
                    videoSrc={item.output_video ? `http://127.0.0.1:8000${item.output_video}` : null}
                    playing={isPlaying}
                    showPlay={false}
                  />
                  <button
                    type="button"
                    className="poster-play-orb"
                    aria-label={isPlaying ? `Pause ${item.title}` : `Play ${item.title}`}
                  >
                    {isPlaying ? <IconPause size={16} /> : <IconPlay size={16} />}
                  </button>
                </div>

                <div className="poster-wave">
                  <SoundWaveform bars={26} height={36} active={isPlaying} />
                </div>

                <div className="poster-body">
                  <h3>{item.title}</h3>
                  <p>{item.foley_prompt}</p>
                </div>

                {(onOpenResult || onOpenStudio) && isCenter && (
                  <div className="poster-actions" onClick={(e) => e.stopPropagation()}>
                    {onOpenResult && (
                      <button
                        type="button"
                        className="btn-glow poster-act-btn"
                        onClick={() => {
                          stopFoleyLoop()
                          onOpenResult(item)
                        }}
                      >
                        Result <IconArrowRight size={13} />
                      </button>
                    )}
                    {onOpenStudio && (
                      <button
                        type="button"
                        className="btn-glass poster-act-btn"
                        onClick={() => {
                          stopFoleyLoop()
                          onOpenStudio(item)
                        }}
                      >
                        <IconSliders size={13} /> Studio
                      </button>
                    )}
                  </div>
                )}
              </article>
            )
          })}
        </div>

        {/* Left / Right arc navigation buttons */}
        <button
          type="button"
          className="arc-nav-btn arc-prev glass-panel"
          onClick={() => stepCarousel(-1)}
          aria-label="Previous 3D Foley card"
        >
          ‹
        </button>
        <button
          type="button"
          className="arc-nav-btn arc-next glass-panel"
          onClick={() => stepCarousel(1)}
          aria-label="Next 3D Foley card"
        >
          ›
        </button>
      </div>

      <div className="curved-callouts">
        {leftCallout ? <span className="chrome-display">{leftCallout}</span> : <span />}
        <span className="curved-hint">Drag or click any card to switch scenes • Click center card to preview audio</span>
        {rightCallout ? <span className="chrome-display">{rightCallout}</span> : <span />}
      </div>
    </div>
  )
}
