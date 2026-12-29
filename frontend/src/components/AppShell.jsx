import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useApp } from '../context/useApp'
import AuroraBackground from './AuroraBackground'
import BrandLogo from './BrandLogo'
import {
  IconBell,
  IconCheck,
  IconChevronDown,
  IconClose,
  IconFolder,
  IconHome,
  IconLogout,
  IconMenu,
  IconSettings,
  IconSliders,
  IconUploadCloud,
} from './Icons'
import './AppShell.css'

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', Icon: IconHome },
  { to: '/upload', label: 'Upload Video', Icon: IconUploadCloud },
  { to: '/projects', label: 'My Projects', Icon: IconFolder },
  { to: '/studio', label: 'Edit Studio', Icon: IconSliders },
  { to: '/settings', label: 'Settings', Icon: IconSettings },
]

export default function AppShell({ children, pageTitle = '', subtitle = '', wide = false, studioMode = false }) {
  const {
    user,
    notifications,
    markNotificationsRead,
    activeJob,
    acknowledgeJob,
    logout,
    showToast,
  } = useApp()
  const navigate = useNavigate()
  const location = useLocation()
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [accountOpen, setAccountOpen] = useState(false)

  const notifRef = useRef(null)
  const accountRef = useRef(null)

  const unreadCount = notifications.filter((n) => n.unread).length
  const jobIsUploading = activeJob.status === 'uploading'
  const jobIsProcessing = activeJob.status === 'processing'
  const jobIsRunning = jobIsUploading || jobIsProcessing
  const jobFinishedUnseen = activeJob.status === 'completed' && !activeJob.acknowledged

  useEffect(() => {
    function handleOutsideClick(e) {
      if (notifRef.current && !notifRef.current.contains(e.target)) {
        setNotifOpen(false)
      }
      if (accountRef.current && !accountRef.current.contains(e.target)) {
        setAccountOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutsideClick)
    return () => document.removeEventListener('mousedown', handleOutsideClick)
  }, [])

  function handleLogout() {
    setAccountOpen(false)
    sessionStorage.setItem('mimic_explicit_logout', '1')
    logout()
    showToast('Signed out of MIMIC workspace.', 'info')
    navigate('/login', { replace: true, state: null })
  }

  function handleToggleNotif() {
    const next = !notifOpen
    setNotifOpen(next)
    setAccountOpen(false)
    if (next && unreadCount > 0) {
      markNotificationsRead()
    }
  }

  function handleOpenFinishedResult() {
    acknowledgeJob()
    navigate('/result', { state: activeJob.resultData })
  }

  return (
    <div className="app-shell">
      <AuroraBackground />

      {sidebarOpen && (
        <div
          className="shell-backdrop"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside className={`shell-sidebar ${sidebarOpen ? 'is-open' : ''}`}>
        <div className="shell-sidebar-top">
          <Link to="/" className="shell-logo-link" onClick={() => setSidebarOpen(false)}>
            <BrandLogo size="sm" />
          </Link>
          <button
            type="button"
            className="shell-close-mobile"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation"
          >
            <IconClose size={18} />
          </button>
        </div>

        <div className="shell-nav-section-label">Workspace</div>
        <nav className="shell-nav" aria-label="Workspace Navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.Icon
            const showUploadPct = item.to === '/upload' && jobIsUploading
            const showProcState = item.to === '/upload' && jobIsProcessing
            const showJobDone = item.to === '/upload' && jobFinishedUnseen
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) =>
                  `shell-nav-item ${isActive ? 'is-active' : ''}`
                }
              >
                <span className="nav-icon-wrap">
                  <Icon size={17} />
                </span>
                <span>{item.label}</span>
                {showUploadPct && (
                  <span className="nav-job-pill">{activeJob.progress}%</span>
                )}
                {showProcState && (
                  <span className="nav-job-pill is-live">Live</span>
                )}
                {showJobDone && (
                  <span className="nav-job-pill is-ready">Ready</span>
                )}
              </NavLink>
            )
          })}
        </nav>

        <div className="shell-sidebar-footer">
          <div className="sidebar-user-row">
            <Link to="/settings" className="sidebar-user-link" onClick={() => setSidebarOpen(false)}>
              <span className="sidebar-user-avatar">{user.initials || 'U'}</span>
              <span className="sidebar-user-meta">
                <strong>{user.name || 'Creator'}</strong>
                <small>{user.email || 'Workspace account'}</small>
              </span>
            </Link>
            <button
              type="button"
              className="sidebar-logout-icon"
              onClick={handleLogout}
              title="Sign out"
              aria-label="Sign out"
            >
              <IconLogout size={16} />
            </button>
          </div>
        </div>
      </aside>

      <div className={`shell-content-wrap ${studioMode ? 'is-studio' : ''}`}>
        {!studioMode ? (
          <header className="shell-topbar">
            <div className="topbar-left">
              <button
                type="button"
                className="topbar-menu-btn"
                onClick={() => setSidebarOpen(true)}
                aria-label="Open menu"
              >
                <IconMenu size={20} />
              </button>
              {pageTitle && (
                <div className="topbar-heading">
                  <h1>{pageTitle}</h1>
                  {subtitle && <p>{subtitle}</p>}
                </div>
              )}
            </div>

            <div className="topbar-actions">
              {jobIsRunning && location.pathname !== '/upload' && (
                <button
                  type="button"
                  className="topbar-job-chip is-running"
                  onClick={() => navigate('/upload')}
                  title="Return to active upload and processing status"
                >
                  <span className="chip-spinner" />
                  <span>
                    {jobIsUploading ? `Uploading ${activeJob.progress}%` : 'Processing Audio...'}
                  </span>
                </button>
              )}

              {jobFinishedUnseen && location.pathname !== '/result' && (
                <button
                  type="button"
                  className="topbar-job-chip is-done"
                  onClick={handleOpenFinishedResult}
                  title="Open completed video result"
                >
                  <IconCheck size={14} />
                  <span>Result Ready</span>
                </button>
              )}

              <div className="notif-wrap" ref={notifRef}>
                <button
                  type="button"
                  className="icon-circle-btn"
                  onClick={handleToggleNotif}
                  aria-label="Notifications"
                  aria-expanded={notifOpen}
                >
                  <IconBell size={17} />
                  {unreadCount > 0 && <span className="notif-dot" />}
                </button>

                {notifOpen && (
                  <div className="notif-dropdown anim-up">
                    <div className="notif-head">
                      <span>Activity</span>
                      <button type="button" onClick={() => setNotifOpen(false)} aria-label="Close notifications">
                        <IconClose size={14} />
                      </button>
                    </div>
                    <div className="notif-list">
                      {notifications.length === 0 ? (
                        <div className="notif-item is-empty">
                          <strong>No notifications yet</strong>
                          <p>Completed jobs and exports appear here.</p>
                        </div>
                      ) : (
                        notifications.map((n) => (
                          <div key={n.id} className="notif-item">
                            <strong>{n.title}</strong>
                            <p>{n.message}</p>
                            <small>{n.time}</small>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                )}
              </div>

              <div className="account-menu-wrap" ref={accountRef}>
                <button
                  type="button"
                  className="account-trigger-btn"
                  onClick={() => {
                    setAccountOpen((v) => !v)
                    setNotifOpen(false)
                  }}
                  aria-expanded={accountOpen}
                  aria-label="Account menu"
                >
                  <span className="avatar-initials">{user.initials || 'U'}</span>
                  <span className="account-trigger-name">{(user.name || 'Account').split(' ')[0]}</span>
                  <IconChevronDown size={14} />
                </button>

                {accountOpen && (
                  <div className="account-dropdown anim-up">
                    <div className="account-dropdown-head">
                      <strong>{user.name || 'Creator'}</strong>
                      <span>{user.email || 'Authenticated session'}</span>
                    </div>
                    <div className="account-dropdown-links">
                      <Link
                        to="/settings"
                        className="account-menu-item"
                        onClick={() => setAccountOpen(false)}
                      >
                        <IconSettings size={14} /> Profile &amp; Settings
                      </Link>
                      <button
                        type="button"
                        className="account-menu-item is-danger"
                        onClick={handleLogout}
                      >
                        <IconLogout size={14} /> Sign Out
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </header>
        ) : (
          <div className="studio-mobile-bar">
            <button
              type="button"
              className="topbar-menu-btn is-always-mobile"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open navigation menu"
            >
              <IconMenu size={18} />
            </button>
            <span className="studio-mobile-brand">MIMIC Studio</span>
          </div>
        )}

        <main className={`shell-main page-enter ${wide ? 'is-wide' : ''} ${studioMode ? 'is-studio' : ''}`}>
          {children}
        </main>
      </div>
    </div>
  )
}
