import { useState } from 'react'
import { useApp } from '../context/useApp'
import AppShell from '../components/AppShell'
import { IconCheck, IconReset, IconSparkles, IconUser } from '../components/Icons'
import './Settings.css'

function SettingsFormContent({ user, authConfig, recentAuthLogs, configureGoogleClientId, updateUserProfile, settings, setSettings, resetDemoProjects, showToast }) {
  const [draftName, setDraftName] = useState(null)
  const [draftEmail, setDraftEmail] = useState(null)
  const [apiUrl, setApiUrl] = useState(settings.apiUrl)
  const [apiStatus, setApiStatus] = useState('idle') // idle | checking | online | offline
  const [googleClientIdInput, setGoogleClientIdInput] = useState(authConfig?.googleClientId || '')
  const [savingGoogle, setSavingGoogle] = useState(false)

  const nameValue = draftName !== null ? draftName : (user.name || '')
  const emailValue = draftEmail !== null ? draftEmail : (user.email || '')

  async function handleSaveGoogle(e) {
    e.preventDefault()
    setSavingGoogle(true)
    const res = await configureGoogleClientId(googleClientIdInput)
    setSavingGoogle(false)
    if (!res.ok) {
      showToast(res.error || 'Enter a valid Google OAuth Client ID.', 'error')
      return
    }
    showToast('Google OAuth Client ID saved to PostgreSQL & enabled!', 'success')
  }

  async function handleSaveProfile(e) {
    e.preventDefault()
    const cleanName = nameValue.trim() || 'Creator'
    const cleanEmail = emailValue.trim() || user.email
    setSettings((prev) => ({ ...prev, apiUrl: apiUrl.trim() || 'http://127.0.0.1:8000' }))
    await updateUserProfile({ name: cleanName, email: cleanEmail })
    setDraftName(null)
    setDraftEmail(null)
    showToast('Profile saved to PostgreSQL & engine settings updated!', 'success')
  }

  async function handlePingBackend() {
    setApiStatus('checking')
    try {
      const url = (apiUrl || 'http://127.0.0.1:8000').replace(/\/$/, '')
      const res = await fetch(`${url}/`)
      if (res.ok) {
        setApiStatus('online')
        showToast('MIMIC Python backend is online and ready!', 'success')
      } else {
        setApiStatus('offline')
        showToast('Backend responded with non-OK status.', 'error')
      }
    } catch {
      setApiStatus('offline')
      showToast('Backend not reachable at this URL yet.', 'error')
    }
  }

  return (
    <div className="settings-grid">
      {/* Profile Card */}
      <form className="settings-card glass-panel anim-up" onSubmit={handleSaveProfile}>
        <div className="settings-card-head">
          <span className="settings-icon"><IconUser size={18} /></span>
          <div>
            <h2>Creator Profile</h2>
            <p>
              Account #{user.id || '—'} • <code>{user.email || 'Not signed in'}</code> •{' '}
              {user.plan || 'Free'} Plan
            </p>
          </div>
        </div>

        <div className="settings-fields">
          <label>
            Display Name
            <input
              type="text"
              value={nameValue}
              onChange={(e) => setDraftName(e.target.value)}
              placeholder="Your name"
            />
          </label>

          <label>
            Email Address
            <input
              type="email"
              value={emailValue}
              onChange={(e) => setDraftEmail(e.target.value)}
              placeholder="you@mimic.ai"
            />
          </label>

          <label>
            FastAPI Backend URL
            <div className="api-url-row">
              <input
                type="text"
                value={apiUrl}
                onChange={(e) => setApiUrl(e.target.value)}
                placeholder="http://127.0.0.1:8000"
              />
              <button type="button" className="btn-glass ping-btn" onClick={handlePingBackend}>
                {apiStatus === 'checking' ? 'Checking...' : 'Test API'}
              </button>
            </div>
            {apiStatus !== 'idle' && (
              <small className={`api-badge ${apiStatus}`}>
                {apiStatus === 'online'
                  ? '● Connected to MIMIC FastAPI server'
                  : apiStatus === 'offline'
                    ? '● Offline (Demo previews still available)'
                    : 'Checking connection...'}
              </small>
            )}
          </label>
        </div>

        <button type="submit" className="btn-glow save-settings-btn">
          <IconCheck size={15} /> Save Changes
        </button>
      </form>

      {/* Foley AI Preferences */}
      <div className="settings-card glass-panel anim-up delay-1">
        <div className="settings-card-head">
          <span className="settings-icon"><IconSparkles size={18} /></span>
          <div>
            <h2>AI Foley &amp; Audio Engine</h2>
            <p>Customize default output quality and Edit Studio behavior</p>
          </div>
        </div>

        <div className="settings-fields">
          <label>
            Default Output Sample Rate
            <select
              value={settings.audioQuality}
              onChange={(e) => setSettings((s) => ({ ...s, audioQuality: e.target.value }))}
            >
              <option value="Studio 48kHz WAV/AAC">Studio 48kHz WAV/AAC</option>
              <option value="Standard 44.1kHz AAC">Standard 44.1kHz AAC</option>
              <option value="Cinema Lossless 96kHz">Cinema Lossless 96kHz</option>
            </select>
          </label>

          <div className="setting-toggle-row">
            <div>
              <strong>Auto-Normalize Foley Levels</strong>
              <small>Prevents clipping on high-impact sound effects</small>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={settings.autoNormalize}
              className={`studio-switch ${settings.autoNormalize ? 'is-on' : ''}`}
              onClick={() =>
                setSettings((s) => ({ ...s, autoNormalize: !s.autoNormalize }))
              }
            >
              <span />
            </button>
          </div>

          <div className="setting-toggle-row">
            <div>
              <strong>High-Precision Action Detection</strong>
              <small>Samples extra frames for subtle physical interactions</small>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={settings.highPrecisionDetection}
              className={`studio-switch ${settings.highPrecisionDetection ? 'is-on' : ''}`}
              onClick={() =>
                setSettings((s) => ({
                  ...s,
                  highPrecisionDetection: !s.highPrecisionDetection,
                }))
              }
            >
              <span />
            </button>
          </div>
        </div>

        <div className="settings-danger-row">
          <button type="button" className="btn-glass" onClick={resetDemoProjects}>
            <IconReset size={15} /> Load Sample Projects
          </button>
        </div>
      </div>

      {/* PostgreSQL Database & Google OAuth Card */}
      <form className="settings-card settings-card-wide glass-panel anim-up delay-2" onSubmit={handleSaveGoogle}>
        <div className="settings-card-head">
          <span className="settings-icon"><IconCheck size={18} /></span>
          <div>
            <h2>PostgreSQL Database &amp; Google Authentication</h2>
            <p>
              PostgreSQL (<code>{authConfig?.dbHost || '127.0.0.1'}:{authConfig?.dbPort || 5432}/{authConfig?.dbName || 'mimic'}</code>) •{' '}
              {authConfig?.dbReady ? 'Connected' : 'Credentials Pending'} •{' '}
              {authConfig?.usersCount ?? 0} registered user(s) •{' '}
              {authConfig?.googleEnabled ? 'Google Sign-In Enabled' : 'Google Client ID Optional'}
            </p>
          </div>
        </div>

        <div className="settings-fields">
          <label>
            Google OAuth 2.0 Client ID (Origin: {window.location.origin})
            <div className="api-url-row">
              <input
                type="text"
                value={googleClientIdInput}
                onChange={(e) => setGoogleClientIdInput(e.target.value)}
                placeholder="123456789-abc.apps.googleusercontent.com"
              />
              <button type="submit" className="btn-glow ping-btn" disabled={savingGoogle}>
                {savingGoogle ? 'Saving...' : 'Enable Google Auth'}
              </button>
            </div>
          </label>

          {recentAuthLogs?.length > 0 && (
            <div className="pg-logs-block">
              <small className="pg-logs-title">
                Recent PostgreSQL Auth Activity (<code>public.auth_logs</code>)
              </small>
              <div className="pg-logs-list">
                {recentAuthLogs.map((entry) => (
                  <div key={entry.id} className="pg-log-item">
                    <span className="pg-log-event">{entry.event_type}</span>
                    <span className="pg-log-detail">{entry.detail || entry.provider}</span>
                    <span className="pg-log-time">
                      {entry.created_at ? new Date(entry.created_at).toLocaleString() : ''}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </form>
    </div>
  )
}

export default function Settings() {
  const {
    user,
    authConfig,
    recentAuthLogs,
    configureGoogleClientId,
    updateUserProfile,
    settings,
    setSettings,
    resetDemoProjects,
    showToast,
  } = useApp()

  return (
    <AppShell
      pageTitle="Settings"
      subtitle="Manage your creator profile, AI audio preferences, and PostgreSQL connection."
    >
      <SettingsFormContent
        key={user.id || 'guest'}
        user={user}
        authConfig={authConfig}
        recentAuthLogs={recentAuthLogs}
        configureGoogleClientId={configureGoogleClientId}
        updateUserProfile={updateUserProfile}
        settings={settings}
        setSettings={setSettings}
        resetDemoProjects={resetDemoProjects}
        showToast={showToast}
      />
    </AppShell>
  )
}
