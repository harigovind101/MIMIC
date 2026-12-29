import { useEffect } from 'react'
import { IconClose } from '../Icons'
import './Primitives.css'

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  loading = false,
  disabled = false,
  className = '',
  type = 'button',
  ...props
}) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`ui-btn ui-btn-${variant} ui-btn-${size} ${className}`.trim()}
      {...props}
    >
      {loading && <Spinner size={14} />}
      {children}
    </button>
  )
}

export function Card({
  children,
  variant = 'default',
  interactive = false,
  className = '',
  ...props
}) {
  const variantClass =
    variant === 'elevated'
      ? 'ui-card-elevated'
      : variant === 'subtle'
        ? 'ui-card-subtle'
        : ''
  return (
    <div
      className={`ui-card ${variantClass} ${interactive ? 'ui-card-interactive' : ''} ${className}`.trim()}
      {...props}
    >
      {children}
    </div>
  )
}

export function StatusBadge({
  children,
  tone = 'neutral',
  dot = false,
  className = '',
}) {
  return (
    <span className={`ui-badge ui-badge-${tone} ${className}`.trim()}>
      {dot && <span className="ui-badge-dot" aria-hidden="true" />}
      {children}
    </span>
  )
}

export function Spinner({ size = 18 }) {
  return (
    <span
      className="ui-spinner"
      style={{ width: size, height: size }}
      aria-hidden="true"
    />
  )
}

export function LoadingState({ message = 'Loading workspace...' }) {
  return (
    <div className="ui-loading-state" role="status" aria-live="polite">
      <Spinner size={24} />
      <span>{message}</span>
    </div>
  )
}

export function EmptyState({ icon, title, description, actions, className = '' }) {
  return (
    <div className={`ui-empty-state ${className}`.trim()}>
      {icon && <div className="ui-empty-icon">{icon}</div>}
      <h3>{title}</h3>
      {description && <p>{description}</p>}
      {actions && <div className="ui-empty-actions">{actions}</div>}
    </div>
  )
}

export function Modal({ open, onClose, title, children, maxWidth = 540, closeDisabled = false }) {
  useEffect(() => {
    if (!open) return undefined
    function handleEsc(e) {
      if (e.key === 'Escape' && !closeDisabled) onClose?.()
    }
    window.addEventListener('keydown', handleEsc)
    return () => window.removeEventListener('keydown', handleEsc)
  }, [open, onClose, closeDisabled])

  if (!open) return null

  return (
    <div
      className="ui-modal-backdrop"
      onClick={() => {
        if (!closeDisabled) onClose?.()
      }}
      role="dialog"
      aria-modal="true"
    >
      <div
        className="ui-modal-panel"
        style={{ maxWidth }}
        onClick={(e) => e.stopPropagation()}
      >
        {(title || !closeDisabled) && (
          <div className="ui-modal-head">
            <h3>{title}</h3>
            {!closeDisabled && (
              <button
                type="button"
                className="ui-modal-close"
                onClick={onClose}
                aria-label="Close modal"
              >
                <IconClose size={16} />
              </button>
            )}
          </div>
        )}
        {children}
      </div>
    </div>
  )
}

export function Tooltip({ text, children }) {
  if (!text) return children
  return (
    <span className="ui-tooltip-wrap">
      {children}
      <span className="ui-tooltip-bubble" role="tooltip">
        {text}
      </span>
    </span>
  )
}

export function IndeterminateBar() {
  return (
    <div className="ui-indeterminate-track" role="progressbar" aria-busy="true">
      <div className="ui-indeterminate-bar" />
    </div>
  )
}
