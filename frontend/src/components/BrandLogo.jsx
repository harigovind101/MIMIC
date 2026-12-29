import './BrandLogo.css'

export default function BrandLogo({ size = 'md', subtitle = '', showSub = false }) {
  return (
    <div className={`mimic-brand mimic-brand-${size}`}>
      <div className="mimic-wave-mark" aria-hidden="true">
        <span className="m-bar b1" />
        <span className="m-bar b2" />
        <span className="m-bar b3" />
        <span className="m-bar b4" />
        <span className="m-bar b5" />
      </div>
      <div className="mimic-brand-text">
        <span className="mimic-wordmark">MIMIC</span>
        {showSub && (
          <span className="mimic-subtitle">
            {subtitle || 'Create. Generate. Enhance.'}
          </span>
        )}
      </div>
    </div>
  )
}
