import { useRef } from 'react'
import { IconPlay } from './Icons'
import './ProjectThumb.css'

export default function ProjectThumb({
  theme = 'walking',
  videoSrc = null,
  showPlay = true,
  playing = false,
  animateOnHover = false,
}) {
  const videoRef = useRef(null)

  function handleMouseEnter() {
    if (animateOnHover && videoRef.current) {
      videoRef.current.play().catch(() => {})
    }
  }

  function handleMouseLeave() {
    if (animateOnHover && videoRef.current) {
      videoRef.current.pause()
    }
  }

  if (videoSrc) {
    return (
      <div
        className={`project-thumb has-video ${playing ? 'is-playing' : ''} ${animateOnHover ? 'animate-hover' : ''}`}
        onMouseEnter={handleMouseEnter}
        onMouseLeave={handleMouseLeave}
      >
        <video
          ref={videoRef}
          src={videoSrc}
          muted
          loop
          playsInline
          preload="metadata"
        />
        {showPlay && (
          <span className="thumb-play-badge">
            <IconPlay size={14} />
          </span>
        )}
      </div>
    )
  }

  return (
    <div
      className={`project-thumb thumb-${theme} ${playing ? 'is-playing' : ''} ${animateOnHover ? 'animate-hover' : ''}`}
    >
      {theme === 'walking' && (
        <svg viewBox="0 0 240 135" fill="none" className="thumb-svg">
          <defs>
            <linearGradient id="walkSky" x1="0" y1="0" x2="0" y2="135" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#13192e" />
              <stop offset="58%" stopColor="#1e2749" />
              <stop offset="100%" stopColor="#0d111d" />
            </linearGradient>
          </defs>
          <rect width="240" height="135" fill="url(#walkSky)" />
          {/* Ambient drifting cloud / moon halo */}
          <g className="anim-walk-cloud">
            <circle cx="52" cy="34" r="14" fill="#93c5fd" opacity="0.16" />
            <ellipse cx="186" cy="36" rx="22" ry="7" fill="#cbd5e1" opacity="0.14" />
          </g>
          {/* Pavement */}
          <path d="M0 95 L240 95 L240 135 L0 135 Z" fill="#141827" />
          <path d="M90 95 L150 95 L200 135 L40 135 Z" fill="#232b42" opacity="0.8" />
          <line
            x1="120"
            y1="96"
            x2="120"
            y2="135"
            stroke="#818cf8"
            strokeWidth="2.2"
            strokeDasharray="7 6"
            className="anim-road-dash"
          />
          {/* Walking Figure */}
          <g className="anim-walker-body">
            <circle cx="120" cy="46" r="9.5" fill="#e2e8f0" />
            <line x1="120" y1="57" x2="120" y2="85" stroke="#f8fafc" strokeWidth="5.5" strokeLinecap="round" />
            <line x1="120" y1="63" x2="105" y2="79" stroke="#cbd5e1" strokeWidth="4.2" strokeLinecap="round" className="anim-arm-l" />
            <line x1="120" y1="63" x2="135" y2="79" stroke="#f8fafc" strokeWidth="4.2" strokeLinecap="round" className="anim-arm-r" />
            <line x1="120" y1="85" x2="108" y2="112" stroke="#cbd5e1" strokeWidth="5" strokeLinecap="round" className="anim-leg-l" />
            <line x1="120" y1="85" x2="132" y2="112" stroke="#f8fafc" strokeWidth="5" strokeLinecap="round" className="anim-leg-r" />
          </g>
        </svg>
      )}

      {theme === 'car' && (
        <svg viewBox="0 0 240 135" fill="none" className="thumb-svg">
          <rect width="240" height="135" fill="#0d111c" />
          {/* Passing city lights */}
          <g className="anim-car-bg">
            <circle cx="44" cy="44" r="2.5" fill="#818cf8" opacity="0.45" />
            <circle cx="110" cy="32" r="2" fill="#93c5fd" opacity="0.4" />
            <circle cx="182" cy="48" r="2.5" fill="#818cf8" opacity="0.45" />
            <circle cx="222" cy="36" r="2" fill="#cbd5e1" opacity="0.35" />
          </g>
          <rect y="86" width="240" height="49" fill="#151a2b" />
          <line
            x1="0"
            y1="118"
            x2="240"
            y2="118"
            stroke="#6366f1"
            strokeWidth="2.5"
            strokeDasharray="18 14"
            className="anim-car-road"
          />
          {/* Headlight beam */}
          <polygon points="198,82 240,70 240,104 198,89" fill="#93c5fd" opacity="0.18" className="anim-headlight" />
          {/* Car chassis + suspension bounce */}
          <g className="anim-car-body">
            <path d="M40 88 L68 58 L158 58 L194 84 L205 94 L34 94 Z" fill="#2b334b" stroke="#94a3b8" strokeWidth="1.5" />
            <path d="M74 62 L148 62 L170 80 L60 80 Z" fill="#0f172a" opacity="0.9" />
            <circle cx="198" cy="85" r="4.5" fill="#7dd3fc" />
            {/* Front & Rear spinning wheels */}
            <g className="anim-wheel-l">
              <circle cx="72" cy="96" r="14" fill="#090c14" stroke="#818cf8" strokeWidth="3" />
              <line x1="61" y1="96" x2="83" y2="96" stroke="#a5b4fc" strokeWidth="1.6" />
              <line x1="72" y1="85" x2="72" y2="107" stroke="#a5b4fc" strokeWidth="1.6" />
            </g>
            <g className="anim-wheel-r">
              <circle cx="172" cy="96" r="14" fill="#090c14" stroke="#818cf8" strokeWidth="3" />
              <line x1="161" y1="96" x2="183" y2="96" stroke="#a5b4fc" strokeWidth="1.6" />
              <line x1="172" y1="85" x2="172" y2="107" stroke="#a5b4fc" strokeWidth="1.6" />
            </g>
          </g>
        </svg>
      )}

      {theme === 'door' && (
        <svg viewBox="0 0 240 135" fill="none" className="thumb-svg">
          <rect width="240" height="135" fill="#10121c" />
          {/* Doorway interior warm light */}
          <rect x="66" y="18" width="108" height="104" fill="#1e2438" rx="3" />
          <polygon points="72,22 168,22 168,120 72,120" fill="#fde68a" opacity="0.18" className="anim-door-glow" />
          <polygon points="72,120 168,120 198,135 58,135" fill="#fde68a" opacity="0.12" className="anim-door-glow" />
          {/* Swinging door panel */}
          <g className="anim-door-leaf">
            <rect x="72" y="22" width="96" height="98" fill="#5b341b" stroke="#a5b4fc" strokeWidth="1.5" rx="2" />
            <rect x="84" y="34" width="32" height="34" fill="#432512" rx="2" />
            <rect x="124" y="34" width="32" height="34" fill="#432512" rx="2" />
            <circle cx="155" cy="72" r="4.2" fill="#fbbf24" />
          </g>
          <rect y="120" width="240" height="15" fill="#0a0c14" />
        </svg>
      )}

      {theme === 'rain' && (
        <svg viewBox="0 0 240 135" fill="none" className="thumb-svg">
          <rect width="240" height="135" fill="#0b101d" />
          <rect y="95" width="240" height="40" fill="#141c2f" />
          {/* Expanding water ripples */}
          <ellipse cx="116" cy="112" rx="44" ry="7" stroke="#38bdf8" strokeWidth="1.5" className="anim-ripple-1" />
          <ellipse cx="116" cy="112" rx="24" ry="4" stroke="#818cf8" strokeWidth="1.5" className="anim-ripple-2" />
          <ellipse cx="176" cy="116" rx="28" ry="4.5" stroke="#7dd3fc" strokeWidth="1.3" className="anim-ripple-3" />
          {/* Falling rain streaks */}
          <g className="anim-rain-group-a">
            <line x1="35" y1="8" x2="22" y2="54" stroke="#7dd3fc" strokeWidth="1.6" strokeLinecap="round" opacity="0.7" />
            <line x1="88" y1="16" x2="75" y2="62" stroke="#a5b4fc" strokeWidth="1.6" strokeLinecap="round" opacity="0.65" />
            <line x1="142" y1="6" x2="129" y2="52" stroke="#7dd3fc" strokeWidth="1.6" strokeLinecap="round" opacity="0.7" />
            <line x1="198" y1="14" x2="185" y2="60" stroke="#a5b4fc" strokeWidth="1.6" strokeLinecap="round" opacity="0.65" />
          </g>
          <g className="anim-rain-group-b">
            <line x1="60" y1="-10" x2="47" y2="36" stroke="#a5b4fc" strokeWidth="1.5" strokeLinecap="round" opacity="0.6" />
            <line x1="115" y1="-4" x2="102" y2="42" stroke="#7dd3fc" strokeWidth="1.5" strokeLinecap="round" opacity="0.65" />
            <line x1="170" y1="-12" x2="157" y2="34" stroke="#a5b4fc" strokeWidth="1.5" strokeLinecap="round" opacity="0.6" />
            <line x1="224" y1="-6" x2="211" y2="40" stroke="#7dd3fc" strokeWidth="1.5" strokeLinecap="round" opacity="0.65" />
          </g>
        </svg>
      )}

      {theme === 'soccer' && (
        <svg viewBox="0 0 240 135" fill="none" className="thumb-svg">
          <defs>
            <linearGradient id="fieldGrad" x1="0" y1="0" x2="0" y2="135" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#14213d" />
              <stop offset="56%" stopColor="#1e293b" />
              <stop offset="56%" stopColor="#14532d" />
              <stop offset="100%" stopColor="#052e16" />
            </linearGradient>
          </defs>
          <rect width="240" height="135" fill="url(#fieldGrad)" />
          {/* Pitch line */}
          <line x1="0" y1="106" x2="240" y2="106" stroke="#bbf7d0" strokeOpacity="0.22" strokeWidth="1.5" />
          {/* Kicking leg */}
          <path
            d="M78 34 L88 78 L66 92"
            stroke="#f8fafc"
            strokeWidth="10"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="anim-kick-leg"
          />
          {/* Impact pulse */}
          <circle cx="114" cy="92" r="18" stroke="#818cf8" strokeWidth="2" className="anim-kick-ring" opacity="0" />
          {/* Soccer ball arc */}
          <g className="anim-soccer-ball">
            <circle cx="118" cy="92" r="17" fill="#f8fafc" stroke="#1e293b" strokeWidth="2" />
            <polygon points="118,83 125,88 122,96 114,96 111,88" fill="#1e293b" />
          </g>
        </svg>
      )}

      {showPlay && (
        <span className="thumb-play-badge">
          <IconPlay size={13} />
        </span>
      )}
    </div>
  )
}
