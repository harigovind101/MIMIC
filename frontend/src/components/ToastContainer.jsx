import { useApp } from '../context/useApp'
import { IconAlertCircle, IconCheck, IconClose, IconSparkles } from './Icons'
import './ToastContainer.css'

export default function ToastContainer() {
  const { toasts, dismissToast } = useApp()

  if (toasts.length === 0) return null

  return (
    <div className="toast-stack" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast-item glass-panel toast-${t.type}`}>
          <span className="toast-icon">
            {t.type === 'success' ? (
              <IconCheck size={15} />
            ) : t.type === 'error' ? (
              <IconAlertCircle size={15} />
            ) : (
              <IconSparkles size={15} />
            )}
          </span>
          <p>{t.message}</p>
          <button
            type="button"
            className="toast-close"
            onClick={() => dismissToast(t.id)}
            aria-label="Dismiss notification"
          >
            <IconClose size={14} />
          </button>
        </div>
      ))}
    </div>
  )
}
