import './Tilt3DCard.css'

/**
 * Clean restrained elevated surface card (preserves API compatibility while keeping UI calm).
 */
export default function Tilt3DCard({
  children,
  className = '',
  onClick,
  style,
  maxTilt,
  glare,
  ...rest
}) {
  void maxTilt
  void glare
  return (
    <div
      className={`tilt-3d-card ${className}`.trim()}
      onClick={onClick}
      style={style}
      {...rest}
    >
      <div className="tilt-3d-inner">{children}</div>
    </div>
  )
}
