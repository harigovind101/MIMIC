import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useApp } from '../context/useApp'
import AuroraBackground from '../components/AuroraBackground'
import BrandLogo from '../components/BrandLogo'
import {
  IconAlertCircle,
  IconArrowRight,
  IconEye,
  IconGitHub,
  IconGoogle,
  IconLock,
  IconMail,
  IconUser,
} from '../components/Icons'
import './AuthPage.css'

const EMAIL_CHECK = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/

export default function AuthPage({ initialTab = 'login' }) {
  const navigate = useNavigate()
  const location = useLocation()
  const {
    authConfig,
    loginWithCredentials,
    signupWithCredentials,
    loginWithGoogleCredential,
    configureGoogleClientId,
    showToast,
  } = useApp()

  const redirectTo = location.state?.from || '/dashboard'

  const [tab, setTab] = useState(initialTab)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [rememberMe, setRememberMe] = useState(true)
  const [showPass, setShowPass] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [errors, setErrors] = useState({})
  const [bannerError, setBannerError] = useState('')

  const [showGoogleSetup, setShowGoogleSetup] = useState(false)
  const [googleClientDraft, setGoogleClientDraft] = useState('')
  const [savingGoogleCfg, setSavingGoogleCfg] = useState(false)
  const [gsiReady, setGsiReady] = useState(false)
  const googleBtnRef = useRef(null)

  const handleGoogleResponse = useCallback(
    async (response) => {
      if (!response?.credential) {
        const msg = 'Google sign-in did not return an identity credential.'
        setBannerError(msg)
        showToast(msg, 'error')
        return
      }
      setSubmitting(true)
      const res = await loginWithGoogleCredential(response.credential, rememberMe)
      setSubmitting(false)
      if (!res.ok) {
        setBannerError(res.error || 'Google authentication failed.')
        showToast(res.error || 'Google authentication failed.', 'error')
        return
      }
      showToast(
        res.isNew ? `Signed up with Google as ${res.name}!` : `Signed in with Google as ${res.name}!`,
        'success'
      )
      navigate(redirectTo, { replace: true })
    },
    [loginWithGoogleCredential, navigate, redirectTo, rememberMe, showToast]
  )

  useEffect(() => {
    const clientId = authConfig?.googleClientId
    if (!authConfig?.googleEnabled || !clientId) return

    let cancelled = false

    function renderGoogleButton() {
      if (cancelled || !window.google?.accounts?.id || !googleBtnRef.current) return
      try {
        window.google.accounts.id.initialize({
          client_id: clientId,
          callback: handleGoogleResponse,
        })
        googleBtnRef.current.innerHTML = ''
        window.google.accounts.id.renderButton(googleBtnRef.current, {
          theme: 'filled_black',
          size: 'large',
          shape: 'pill',
          text: tab === 'signup' ? 'signup_with' : 'signin_with',
          width: 174,
        })
        setGsiReady(true)
      } catch {
        setGsiReady(false)
      }
    }

    if (window.google?.accounts?.id) {
      renderGoogleButton()
      return () => {
        cancelled = true
      }
    }

    const existingScript = document.getElementById('google-gsi-sdk')
    if (existingScript) {
      existingScript.addEventListener('load', renderGoogleButton)
      return () => {
        cancelled = true
        existingScript.removeEventListener('load', renderGoogleButton)
      }
    }

    const script = document.createElement('script')
    script.id = 'google-gsi-sdk'
    script.src = 'https://accounts.google.com/gsi/client'
    script.async = true
    script.defer = true
    script.onload = renderGoogleButton
    script.onerror = () => {
      if (!cancelled) setGsiReady(false)
    }
    document.head.appendChild(script)

    return () => {
      cancelled = true
    }
  }, [authConfig?.googleEnabled, authConfig?.googleClientId, handleGoogleResponse, tab])

  function clearFieldError(field) {
    setBannerError('')
    setErrors((prev) => {
      if (!prev[field]) return prev
      const next = { ...prev }
      delete next[field]
      return next
    })
  }

  function handleFieldBlur(field) {
    if (field === 'email' && email.trim() && !EMAIL_CHECK.test(email.trim())) {
      setErrors((prev) => ({
        ...prev,
        email: 'Enter a valid email address (e.g. name@example.com).',
      }))
    }
    if (field === 'password' && password && password.length < 6) {
      setErrors((prev) => ({
        ...prev,
        password: 'Password must be at least 6 characters.',
      }))
    }
  }

  function handleTabSwitch(nextTab) {
    if (nextTab === tab) return
    setTab(nextTab)
    setErrors({})
    setBannerError('')
    const nextPath = nextTab === 'login' ? '/login' : '/signup'
    if (window.location.pathname !== nextPath) {
      window.history.replaceState(null, '', nextPath)
    }
  }

  async function handleSubmit(e) {
    e.preventDefault()

    try {
      setSubmitting(true)
      const result =
        tab === 'login'
          ? await loginWithCredentials({ email, password, rememberMe })
          : await signupWithCredentials({ name, email, password, confirmPassword })

      setSubmitting(false)

      if (!result.ok) {
        setErrors(result.fieldErrors || {})
        setBannerError(result.error || 'Please check your email and password.')
        showToast(result.error || 'Please check your email and password.', 'error')
        return
      }

      setErrors({})
      setBannerError('')
      showToast(
        tab === 'login' ? `Welcome back, ${result.name}!` : `Account created for ${result.name}!`,
        'success'
      )
      navigate(redirectTo, { replace: true })
    } catch (err) {
      setSubmitting(false)
      const msg = err?.message || 'Unexpected error while verifying login.'
      setBannerError(msg)
      showToast(msg, 'error')
    }
  }

  async function handleSaveGoogleClient(e) {
    e.preventDefault()
    setSavingGoogleCfg(true)
    const res = await configureGoogleClientId(googleClientDraft)
    setSavingGoogleCfg(false)
    if (!res.ok) {
      setBannerError(res.error || 'Invalid Google OAuth Client ID.')
      showToast(res.error || 'Invalid Google OAuth Client ID.', 'error')
      return
    }
    setBannerError('')
    setShowGoogleSetup(false)
    showToast('Google Authentication enabled & saved to PostgreSQL!', 'success')
  }

  function handleGoogleClickFallback() {
    if (!authConfig?.googleEnabled) {
      setShowGoogleSetup((v) => !v)
      return
    }
    if (window.google?.accounts?.id) {
      window.google.accounts.id.prompt()
    } else {
      const msg = 'Google Sign-In SDK could not load (check network/ad-blocker).'
      setBannerError(msg)
      showToast(msg, 'error')
    }
  }

  function handleSocialAuth(provider) {
    const msg = `${provider} OAuth is not configured. Use Email/Password or Google Sign-In.`
    setBannerError(msg)
    showToast(msg, 'info')
  }

  return (
    <div className="auth-page">
      <AuroraBackground variant="auth" />

      <Link to="/" className="auth-back-pill glass-panel">
        ← Back to Home
      </Link>

      <div className="auth-stage page-enter">
        <div className="auth-card glass-panel">
          <div className="auth-logo-wrap">
            <BrandLogo size="lg" showSub subtitle="Create. Generate. Enhance." />
          </div>

          <div className="auth-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'login'}
              className={`auth-tab ${tab === 'login' ? 'is-active' : ''}`}
              onClick={() => handleTabSwitch('login')}
            >
              Login
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'signup'}
              className={`auth-tab ${tab === 'signup' ? 'is-active' : ''}`}
              onClick={() => handleTabSwitch('signup')}
            >
              Sign Up
            </button>
            <span className={`auth-tab-indicator ${tab === 'signup' ? 'is-right' : ''}`} />
          </div>

          {bannerError && (
            <div className="auth-error-banner anim-up" role="alert">
              <IconAlertCircle size={16} />
              <span>{bannerError}</span>
            </div>
          )}

          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            {tab === 'signup' && (
              <div className="auth-field-group anim-up">
                <div className={`auth-field ${errors.name ? 'has-error' : ''}`}>
                  <span className="field-icon"><IconUser size={16} /></span>
                  <input
                    type="text"
                    placeholder="Full Name"
                    value={name}
                    onChange={(e) => {
                      setName(e.target.value)
                      clearFieldError('name')
                    }}
                    required
                  />
                </div>
                {errors.name && <span className="field-error-msg">{errors.name}</span>}
              </div>
            )}

            <div className="auth-field-group">
              <div className={`auth-field ${errors.email ? 'has-error' : ''}`}>
                <span className="field-icon"><IconMail size={16} /></span>
                <input
                  type="email"
                  placeholder="Email Address"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value)
                    clearFieldError('email')
                  }}
                  onBlur={() => handleFieldBlur('email')}
                  autoComplete="email"
                  required
                />
              </div>
              {errors.email && <span className="field-error-msg">{errors.email}</span>}
            </div>

            <div className="auth-field-group">
              <div className={`auth-field ${errors.password ? 'has-error' : ''}`}>
                <span className="field-icon"><IconLock size={16} /></span>
                <input
                  type={showPass ? 'text' : 'password'}
                  placeholder="Password (min. 6 characters)"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value)
                    clearFieldError('password')
                  }}
                  onBlur={() => handleFieldBlur('password')}
                  autoComplete={tab === 'login' ? 'current-password' : 'new-password'}
                  required
                />
                <button
                  type="button"
                  className="field-eye-btn"
                  onClick={() => setShowPass((v) => !v)}
                  aria-label={showPass ? 'Hide password' : 'Show password'}
                >
                  <IconEye size={16} closed={showPass} />
                </button>
              </div>
              {errors.password && <span className="field-error-msg">{errors.password}</span>}
            </div>

            {tab === 'signup' && (
              <div className="auth-field-group anim-up">
                <div className={`auth-field ${errors.confirmPassword ? 'has-error' : ''}`}>
                  <span className="field-icon"><IconLock size={16} /></span>
                  <input
                    type={showPass ? 'text' : 'password'}
                    placeholder="Confirm Password"
                    value={confirmPassword}
                    onChange={(e) => {
                      setConfirmPassword(e.target.value)
                      clearFieldError('confirmPassword')
                    }}
                    autoComplete="new-password"
                    required
                  />
                </div>
                {errors.confirmPassword && (
                  <span className="field-error-msg">{errors.confirmPassword}</span>
                )}
              </div>
            )}

            {tab === 'login' && (
              <div className="auth-options-row">
                <label className="remember-check">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                  />
                  <span>Remember me</span>
                </label>
                <button
                  type="button"
                  className="forgot-link"
                  onClick={() => {
                    const msg = 'Use Sign Up to create a new account stored in PostgreSQL.'
                    setBannerError(msg)
                    showToast(msg, 'info')
                  }}
                >
                  Forgot password?
                </button>
              </div>
            )}

            <button type="submit" className="btn-glow auth-submit-btn" disabled={submitting}>
              {submitting
                ? 'Verifying...'
                : tab === 'login'
                  ? 'Login'
                  : 'Create Account'}
              {!submitting && <IconArrowRight size={16} />}
            </button>
          </form>

          <div className="auth-divider">
            <span>or continue with</span>
          </div>

          <div className="auth-social-row">
            {authConfig?.googleEnabled ? (
              <div className="google-btn-cell">
                <div
                  ref={googleBtnRef}
                  className={`google-gsi-slot ${gsiReady ? 'is-loaded' : ''}`}
                />
                {!gsiReady && (
                  <button
                    type="button"
                    className="social-btn"
                    onClick={handleGoogleClickFallback}
                  >
                    <IconGoogle size={16} /> Google
                  </button>
                )}
              </div>
            ) : (
              <button
                type="button"
                className="social-btn"
                onClick={handleGoogleClickFallback}
              >
                <IconGoogle size={16} /> Google
              </button>
            )}
            <button
              type="button"
              className="social-btn"
              onClick={() => handleSocialAuth('GitHub')}
            >
              <IconGitHub size={16} /> GitHub
            </button>
          </div>

          {showGoogleSetup && !authConfig?.googleEnabled && (
            <form className="google-setup-box anim-up" onSubmit={handleSaveGoogleClient}>
              <strong>Configure Google Authentication</strong>
              <p>
                Create a Web OAuth 2.0 Client ID in{' '}
                <a
                  href="https://console.cloud.google.com/apis/credentials"
                  target="_blank"
                  rel="noreferrer"
                  style={{ color: '#c4b5fd', textDecoration: 'underline' }}
                >
                  Google Cloud Console ↗
                </a>
                , add <code>{window.location.origin}</code> under Authorized JavaScript origins, and paste it below:
              </p>
              <input
                type="text"
                placeholder="123456789-abc.apps.googleusercontent.com"
                value={googleClientDraft}
                onChange={(e) => setGoogleClientDraft(e.target.value)}
                required
              />
              <div className="google-setup-actions">
                <button type="submit" className="btn-glow google-save-btn" disabled={savingGoogleCfg}>
                  {savingGoogleCfg ? 'Saving...' : 'Enable Google Sign-In'}
                </button>
                <button
                  type="button"
                  className="btn-glass google-cancel-btn"
                  onClick={() => setShowGoogleSetup(false)}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          <div className="auth-db-badge">
            <span className="db-dot" />
            <span>
              {authConfig?.dbReady
                ? `PostgreSQL (${authConfig.dbName || 'mimic'}) • ${authConfig.usersCount ?? 0} account${authConfig.usersCount === 1 ? '' : 's'}`
                : 'PostgreSQL 18 • Set PGPASSWORD in backend/.env'}
            </span>
          </div>

          <div className="auth-switch-footer">
            {tab === 'login' ? (
              <>
                Don&apos;t have an account?{' '}
                <button type="button" onClick={() => handleTabSwitch('signup')}>
                  Sign Up
                </button>
              </>
            ) : (
              <>
                Already have an account?{' '}
                <button type="button" onClick={() => handleTabSwitch('login')}>
                  Login
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
