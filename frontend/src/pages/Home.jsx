import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useApp } from '../context/useApp'
import { startFoleyLoop, stopFoleyLoop } from '../utils/soundSynth'
import AuroraBackground from '../components/AuroraBackground'
import AnimatedCounter from '../components/AnimatedCounter'
import BrandLogo from '../components/BrandLogo'
import HeroArtwork from '../components/HeroArtwork'
import InteractiveComparisonStage from '../components/InteractiveComparisonStage'
import InteractiveSoundboard from '../components/InteractiveSoundboard'
import ProjectThumb from '../components/ProjectThumb'
import SoundWaveform from '../components/SoundWaveform'
import AcousticLensShowcase from '../components/AcousticLensShowcase'
import CurvedFoleyGallery from '../components/CurvedFoleyGallery'
import TiltedFoleyStack from '../components/TiltedFoleyStack'
import FloatingDock from '../components/FloatingDock'
import {
  IconArrowRight,
  IconCheck,
  IconClose,
  IconFilm,
  IconMenu,
  IconPause,
  IconPlay,
  IconSparkles,
  IconVolume,
  IconWand,
  IconWaveform,
} from '../components/Icons'
import './Home.css'

const HERO_PILLS = [
  { icon: IconSparkles, title: 'Visual Action Recognition', desc: 'Multi-window R3D-18 + YOLOv8n tracking' },
  { icon: IconWaveform, title: 'Timestamp-Aligned Foley', desc: 'Synthesizes events locked to visual cues' },
  { icon: IconFilm, title: '48kHz Studio Mix', desc: 'Preserves quality and mixes original audio' },
  { icon: IconWand, title: 'Multitrack Edit Studio', desc: 'Adjust gain, fades, trims, and export MP4' },
]

const ENGINE_TELEMETRY = [
  { value: 15, suffix: ' fps', label: 'Temporal Motion Analysis' },
  { value: 48, suffix: ' kHz', label: 'Stereo Audio Mastering' },
  { value: 4, suffix: ' Tracks', label: 'Editable Studio Timeline' },
  { value: 8, suffix: ' Categories', label: 'Built-In Sound Library' },
]

export default function Home() {
  const navigate = useNavigate()
  const { demoModalOpen, setDemoModalOpen, showToast } = useApp()

  const scrollBarRef = useRef(null)
  const [mobileNav, setMobileNav] = useState(false)
  const [foleyEnabled, setFoleyEnabled] = useState(true)
  const [demoPlaying, setDemoPlaying] = useState(true)
  const [contactEmail, setContactEmail] = useState('')
  const [contactMsg, setContactMsg] = useState('')

  useEffect(() => {
    return () => stopFoleyLoop()
  }, [])

  useEffect(() => {
    let ticking = false
    function updateScrollHud() {
      ticking = false
      const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight)
      const ratio = Math.max(0, Math.min(1, window.scrollY / maxScroll))
      if (scrollBarRef.current) {
        scrollBarRef.current.style.transform = `scaleX(${ratio})`
      }
    }

    function onScroll() {
      if (!ticking) {
        ticking = true
        requestAnimationFrame(updateScrollHud)
      }
    }

    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  useEffect(() => {
    const els = document.querySelectorAll('.reveal-on-scroll')
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible')
            observer.unobserve(entry.target)
          }
        })
      },
      { threshold: 0.08 }
    )
    els.forEach((el) => observer.observe(el))
    return () => observer.disconnect()
  }, [])

  function openWatchDemo() {
    setDemoPlaying(true)
    setDemoModalOpen(true)
    if (foleyEnabled) {
      startFoleyLoop('soccer', { volume: 0.85 })
    }
  }

  function handleContactSubmit(e) {
    e.preventDefault()
    if (!contactEmail.trim() || !contactMsg.trim()) {
      showToast('Please enter your email and a short message.', 'error')
      return
    }
    showToast('Thanks! Your message has been received by the MIMIC team.', 'success')
    setContactEmail('')
    setContactMsg('')
  }

  return (
    <div className="home-page" id="home">
      <AuroraBackground variant="hero" />

      <div className="home-scroll-progress-wrap" aria-hidden="true">
        <div ref={scrollBarRef} className="home-scroll-progress-bar" />
      </div>

      <header className="home-nav-wrap">
        <nav className="home-nav">
          <Link to="/" className="home-logo-link">
            <BrandLogo size="md" />
          </Link>

          <div className={`home-nav-links ${mobileNav ? 'is-open' : ''}`}>
            <a href="#home" onClick={() => setMobileNav(false)}>Overview</a>
            <a href="#compare" onClick={() => setMobileNav(false)}>Compare</a>
            <a href="#soundboard" onClick={() => setMobileNav(false)}>Soundboard</a>
            <a href="#lens" onClick={() => setMobileNav(false)}>Acoustic Lens</a>
            <a href="#gallery" onClick={() => setMobileNav(false)}>Categories</a>
            <a href="#engine" onClick={() => setMobileNav(false)}>Pipeline</a>
            <a href="#contact" onClick={() => setMobileNav(false)}>Contact</a>
          </div>

          <div className="home-nav-actions">
            <Link to="/login" className="nav-login-link">Sign in</Link>
            <button
              type="button"
              className="btn-glow nav-cta-btn"
              onClick={() => navigate('/dashboard')}
            >
              Open Studio <IconArrowRight size={14} />
            </button>
            <button
              type="button"
              className="home-mobile-btn"
              onClick={() => setMobileNav((v) => !v)}
              aria-label="Toggle menu"
            >
              {mobileNav ? <IconClose size={19} /> : <IconMenu size={19} />}
            </button>
          </div>
        </nav>
      </header>

      <main className="home-container">
        <section className="hero-frame-shell anim-up">
          <div className="hero-grid">
            <div className="hero-left">
              <div className="hero-eyebrow">
                <IconSparkles size={13} /> AI VIDEO-TO-FOLEY WORKSPACE
              </div>
              <h1 className="hero-headline chrome-display">
                Synchronized Foley Audio{' '}
                <span className="gradient-text">Built for Video</span>
              </h1>
              <p className="hero-subtitle">
                Detect visual actions, track objects across time, generate grounded sound effects with FoleyCrafter, and refine every layer inside Edit Studio.
              </p>

              <div className="hero-cta-row">
                <button
                  type="button"
                  className="btn-glow hero-try-btn"
                  onClick={() => navigate('/upload')}
                >
                  Upload Video <IconArrowRight size={15} />
                </button>
                <button
                  type="button"
                  className="btn-glass hero-demo-btn"
                  onClick={openWatchDemo}
                >
                  <IconPlay size={14} />
                  Watch Preview
                </button>
              </div>
            </div>

            <div className="hero-right">
              <HeroArtwork onPlayDemo={openWatchDemo} />
            </div>
          </div>

          <div className="hero-strip" id="features">
            {HERO_PILLS.map((item) => {
              const Icon = item.icon
              return (
                <div key={item.title} className="strip-card glass-panel glass-panel-hover">
                  <div className="strip-card-inner">
                    <div className="strip-icon">
                      <Icon size={17} />
                    </div>
                    <div className="strip-text">
                      <h3>{item.title}</h3>
                      <p>{item.desc}</p>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>

          <div className="hero-telemetry-grid">
            {ENGINE_TELEMETRY.map((metric) => (
              <div key={metric.label} className="telemetry-stat-pill">
                <strong className="chrome-display">
                  <AnimatedCounter value={metric.value} suffix={metric.suffix} duration={850} />
                </strong>
                <span>{metric.label}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="home-band reveal-on-scroll" id="compare">
          <InteractiveComparisonStage />
        </section>

        <section className="home-band reveal-on-scroll" id="soundboard">
          <InteractiveSoundboard />
        </section>

        <section className="home-band reveal-on-scroll" id="lens">
          <AcousticLensShowcase />
        </section>

        <section className="home-band reveal-on-scroll" id="gallery">
          <div className="section-header">
            <span className="section-pill">FOLEY ARCHIVE</span>
            <h2 className="chrome-display">Foley Sound Categories</h2>
            <p>Browse action-matched soundscapes across footsteps, impacts, vehicles, interiors, and weather.</p>
          </div>
          <CurvedFoleyGallery leftCallout="" rightCallout="" />
        </section>

        <section className="home-band reveal-on-scroll" id="engine">
          <div className="section-header">
            <span className="section-pill">ARCHITECTURE</span>
            <h2 className="chrome-display">End-to-End Inference &amp; Sync Pipeline</h2>
            <p>From multi-window action recognition and dynamic prompting to timestamp-accurate FFmpeg mixing.</p>
          </div>
          <TiltedFoleyStack />
        </section>

        <section className="contact-section glass-panel reveal-on-scroll" id="contact">
          <div className="contact-info">
            <span className="section-pill">CONTACT</span>
            <h2 className="chrome-display">Ready to score your next video?</h2>
            <p>Send a note or open the MIMIC workspace directly to process clips with AI Foley generation.</p>
            <div className="contact-perks">
              <span><IconCheck size={15} /> Multi-event timeline segmentation &amp; sync</span>
              <span><IconCheck size={15} /> Multitrack Edit Studio with FFmpeg export</span>
            </div>
          </div>
          <form className="contact-form" onSubmit={handleContactSubmit}>
            <input
              type="email"
              placeholder="Your email address"
              value={contactEmail}
              onChange={(e) => setContactEmail(e.target.value)}
            />
            <textarea
              rows="3"
              placeholder="Tell us about your video project..."
              value={contactMsg}
              onChange={(e) => setContactMsg(e.target.value)}
            />
            <button type="submit" className="btn-glow">
              Send Message <IconArrowRight size={14} />
            </button>
          </form>
        </section>
      </main>

      <footer className="home-footer">
        <BrandLogo size="sm" />
        <p>AI-Powered Automatic Foley Generation &amp; Multitrack Audio Studio</p>
        <div className="footer-links">
          <Link to="/login">Sign in</Link>
          <Link to="/signup">Create account</Link>
          <Link to="/dashboard">Dashboard</Link>
          <Link to="/studio">Edit Studio</Link>
        </div>
      </footer>

      {demoModalOpen && (
        <div
          className="modal-backdrop"
          onClick={() => {
            stopFoleyLoop()
            setDemoModalOpen(false)
          }}
        >
          <div className="demo-modal glass-panel anim-up" onClick={(e) => e.stopPropagation()}>
            <button
              type="button"
              className="modal-close"
              onClick={() => {
                stopFoleyLoop()
                setDemoModalOpen(false)
              }}
              aria-label="Close demo"
            >
              <IconClose size={16} />
            </button>
            <div className="demo-modal-head">
              <span className="section-pill">INTERACTIVE PREVIEW</span>
              <h3>Kicking Soccer Ball — Synchronized Foley Example</h3>
            </div>
            <div className="demo-stage">
              <div
                className="demo-stage-visual"
                onClick={() => {
                  const next = !demoPlaying
                  setDemoPlaying(next)
                  if (next && foleyEnabled) {
                    startFoleyLoop('soccer', { volume: 0.85 })
                  } else {
                    stopFoleyLoop()
                  }
                }}
              >
                <ProjectThumb theme="soccer" playing={demoPlaying} showPlay={false} />
                <span className="demo-badge">
                  {demoPlaying ? 'Playing' : 'Paused'} • {foleyEnabled ? 'Audio Active' : 'Muted'}
                </span>
              </div>
              <SoundWaveform bars={42} height={54} active={demoPlaying && foleyEnabled} />
            </div>
            <div className="demo-modal-controls">
              <button
                type="button"
                className="btn-glass"
                onClick={() => {
                  const next = !foleyEnabled
                  setFoleyEnabled(next)
                  if (next && demoPlaying) {
                    startFoleyLoop('soccer', { volume: 0.85 })
                  } else {
                    stopFoleyLoop()
                  }
                }}
              >
                <IconVolume size={15} />
                {foleyEnabled ? 'Mute Audio' : 'Enable Audio'}
              </button>
              <button
                type="button"
                className="btn-glass"
                onClick={() => {
                  const next = !demoPlaying
                  setDemoPlaying(next)
                  if (next && foleyEnabled) {
                    startFoleyLoop('soccer', { volume: 0.85 })
                  } else {
                    stopFoleyLoop()
                  }
                }}
              >
                {demoPlaying ? <IconPause size={14} /> : <IconPlay size={14} />}
                {demoPlaying ? 'Pause' : 'Play'}
              </button>
              <button
                type="button"
                className="btn-glow"
                onClick={() => {
                  stopFoleyLoop()
                  setDemoModalOpen(false)
                  navigate('/upload')
                }}
              >
                Upload Your Video <IconArrowRight size={14} />
              </button>
            </div>
          </div>
        </div>
      )}

      <FloatingDock mode="home" />
    </div>
  )
}
