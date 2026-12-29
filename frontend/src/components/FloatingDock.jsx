import { useEffect, useState } from 'react'
import { IconArrowUp } from './Icons'
import './FloatingDock.css'

export default function FloatingDock({ mode = 'workspace' }) {
  const [showBackToTop, setShowBackToTop] = useState(false)

  useEffect(() => {
    if (mode !== 'home') return undefined
    function onScroll() {
      setShowBackToTop(window.scrollY > 420)
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    onScroll()
    return () => window.removeEventListener('scroll', onScroll)
  }, [mode])

  // Keep workspace, auth, and studio pages clean without floating overlays
  if (mode !== 'home' || !showBackToTop) {
    return null
  }

  return (
    <div className="floating-dock">
      <button
        type="button"
        className="fab-circle anim-up"
        onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
        aria-label="Back to top"
        title="Back to top"
      >
        <IconArrowUp size={16} />
      </button>
    </div>
  )
}
