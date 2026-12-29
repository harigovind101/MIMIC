import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AppContext } from './useApp'

const EMPTY_USER = {
  id: null,
  name: '',
  email: '',
  initials: '',
  plan: 'Free',
  avatarUrl: '',
  provider: 'local',
}

const DEFAULT_PROJECTS = [
  {
    id: 'proj-walking',
    title: 'Walking Video',
    timeAgo: '2 min ago',
    status: 'completed',
    action: 'Walking on Pavement',
    confidence: 94.2,
    foley_prompt: 'A person walking steadily on a paved road, realistic footsteps and natural shoe impacts.',
    output_video: null,
    preset: 'walking',
    duration: '0:08',
    theme: 'walking',
  },
  {
    id: 'proj-car',
    title: 'Car Drive',
    timeAgo: '1 hr ago',
    status: 'completed',
    action: 'Driving Sedan',
    confidence: 91.6,
    foley_prompt: 'Smooth car engine hum on asphalt street with subtle tire roll and wind.',
    output_video: null,
    preset: 'walking',
    duration: '0:12',
    theme: 'car',
  },
  {
    id: 'proj-door',
    title: 'Door Open',
    timeAgo: '2 hr ago',
    status: 'completed',
    action: 'Opening Wooden Door',
    confidence: 89.4,
    foley_prompt: 'Wooden door latch click followed by soft hinge creak indoors.',
    output_video: null,
    preset: 'door',
    duration: '0:06',
    theme: 'door',
  },
  {
    id: 'proj-rain',
    title: 'Rain Scene',
    timeAgo: '3 hr ago',
    status: 'completed',
    action: 'Rainfall Street',
    confidence: 96.1,
    foley_prompt: 'Steady rainfall on pavement with atmospheric water droplets.',
    output_video: null,
    preset: 'rain',
    duration: '0:10',
    theme: 'rain',
  },
  {
    id: 'proj-soccer',
    title: 'Soccer Kick',
    timeAgo: '5 hr ago',
    status: 'completed',
    action: 'Kicking Soccer Ball',
    confidence: 88.58,
    foley_prompt: 'Soccer ball kick on grass with crisp turf impact.',
    output_video: null,
    preset: 'kick',
    duration: '0:08',
    theme: 'soccer',
  },
  {
    id: 'proj-studio-1',
    title: 'City Jogger',
    timeAgo: 'Yesterday',
    status: 'completed',
    action: 'Jogging on Trail',
    confidence: 92.3,
    foley_prompt: 'Rhythmic running footsteps on gravel path with light breeze.',
    output_video: null,
    preset: 'walking',
    duration: '0:09',
    theme: 'walking',
  },
  {
    id: 'proj-studio-2',
    title: 'Cafe Entrance',
    timeAgo: 'Yesterday',
    status: 'completed',
    action: 'Glass Door Swing',
    confidence: 90.8,
    foley_prompt: 'Soft door chime and cushioned footstep inside cafe.',
    output_video: null,
    preset: 'door',
    duration: '0:07',
    theme: 'door',
  },
  {
    id: 'proj-studio-3',
    title: 'Storm Rooftop',
    timeAgo: '2 days ago',
    status: 'completed',
    action: 'Heavy Rain Pour',
    confidence: 95.4,
    foley_prompt: 'Dense rain pattering over rooftop concrete with distant rumble.',
    output_video: null,
    preset: 'rain',
    duration: '0:11',
    theme: 'rain',
  },
  {
    id: 'proj-proc-1',
    title: 'Skateboard Trick',
    timeAgo: 'Just now',
    status: 'processing',
    action: 'Skateboarding',
    confidence: 84.0,
    foley_prompt: 'Skateboard wheels rolling and snapping cleanly on concrete.',
    output_video: null,
    preset: 'kick',
    duration: '0:08',
    theme: 'soccer',
  },
  {
    id: 'proj-proc-2',
    title: 'Forest Hike',
    timeAgo: '14 min ago',
    status: 'processing',
    action: 'Hiking Woods',
    confidence: 87.5,
    foley_prompt: 'Crunching dry leaves and twigs underfoot on forest trail.',
    output_video: null,
    preset: 'walking',
    duration: '0:10',
    theme: 'walking',
  },
  {
    id: 'proj-proc-3',
    title: 'Night Highway',
    timeAgo: '32 min ago',
    status: 'processing',
    action: 'Highway Traffic',
    confidence: 91.0,
    foley_prompt: 'Passing vehicle whoosh and smooth highway tire noise.',
    output_video: null,
    preset: 'rain',
    duration: '0:14',
    theme: 'car',
  },
  {
    id: 'proj-proc-4',
    title: 'Locker Slam',
    timeAgo: '45 min ago',
    status: 'processing',
    action: 'Closing Metal Door',
    confidence: 86.2,
    foley_prompt: 'Metallic door thud with subtle hallway echo.',
    output_video: null,
    preset: 'door',
    duration: '0:05',
    theme: 'door',
  },
]

const DEFAULT_SETTINGS = {
  audioQuality: 'Studio 48kHz WAV/AAC',
  autoNormalize: true,
  highPrecisionDetection: true,
  defaultFadeIn: true,
  defaultFadeOut: true,
  apiUrl: 'http://127.0.0.1:8000',
}

const INITIAL_JOB = {
  status: 'idle', // idle | uploading | processing | completed | error
  fileName: '',
  fileSize: 0,
  localPreviewUrl: null,
  progress: 0,
  uploadedBytes: 0,
  totalBytes: 0,
  stageIndex: 0,
  startedAt: null,
  statusMessage: '',
  errorMessage: '',
  resultData: null,
  acknowledged: false,
}

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/
const ENV_GOOGLE_CLIENT_ID = (import.meta.env?.VITE_GOOGLE_CLIENT_ID || '').trim()

function getStoredToken() {
  try {
    return sessionStorage.getItem('mimic_token') || localStorage.getItem('mimic_token') || ''
  } catch {
    return ''
  }
}

function storeSessionToken(token, rememberMe = true) {
  try {
    sessionStorage.setItem('mimic_token', token)
    sessionStorage.setItem('mimic_auth', 'true')
    if (rememberMe) {
      localStorage.setItem('mimic_token', token)
      localStorage.setItem('mimic_auth', 'true')
    } else {
      localStorage.removeItem('mimic_token')
      localStorage.removeItem('mimic_auth')
    }
  } catch {
    // Ignore storage quota issues
  }
}

function clearSessionStorage() {
  try {
    sessionStorage.removeItem('mimic_token')
    sessionStorage.removeItem('mimic_auth')
    localStorage.removeItem('mimic_token')
    localStorage.removeItem('mimic_auth')
    localStorage.removeItem('mimic_user')
    localStorage.removeItem('mimic_projects')
  } catch {
    // Ignore storage errors
  }
}

function getInitials(name) {
  const parts = String(name || 'User')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  if (parts.length === 0) return 'U'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

export function AppProvider({ children }) {
  const [isAuthenticated, setIsAuthenticated] = useState(() => {
    try {
      return Boolean(getStoredToken())
    } catch {
      return false
    }
  })
  const [authLoading, setAuthLoading] = useState(() => {
    try {
      return Boolean(getStoredToken())
    } catch {
      return false
    }
  })

  const [authConfig, setAuthConfig] = useState({
    database: 'postgresql',
    dbHost: '127.0.0.1',
    dbPort: 5432,
    dbName: 'mimic',
    dbReady: false,
    dbError: '',
    googleEnabled: Boolean(ENV_GOOGLE_CLIENT_ID),
    googleClientId: ENV_GOOGLE_CLIENT_ID,
    usersCount: 0,
  })
  const [recentAuthLogs, setRecentAuthLogs] = useState([])

  const [user, setUser] = useState(EMPTY_USER)
  const [projects, setProjects] = useState([])

  const [settings, setSettings] = useState(() => {
    try {
      const saved = localStorage.getItem('mimic_settings')
      return saved ? { ...DEFAULT_SETTINGS, ...JSON.parse(saved) } : DEFAULT_SETTINGS
    } catch {
      return DEFAULT_SETTINGS
    }
  })

  const [notifications, setNotifications] = useState([])
  const [toasts, setToasts] = useState([])
  const [upgradeModalOpen, setUpgradeModalOpen] = useState(false)
  const [demoModalOpen, setDemoModalOpen] = useState(false)

  // Persistent selected file & background upload/processing job across route changes
  const [selectedVideo, setSelectedVideo] = useState(null) // { file, url, name, size }
  const [activeJob, setActiveJob] = useState(INITIAL_JOB)
  const selectedUrlRef = useRef(null)

  useEffect(() => {
    try {
      localStorage.setItem('mimic_settings', JSON.stringify(settings))
    } catch {
      // Ignore storage quota issues
    }
  }, [settings])

  useEffect(() => {
    return () => {
      if (selectedUrlRef.current) URL.revokeObjectURL(selectedUrlRef.current)
    }
  }, [])

  const showToast = useCallback((message, type = 'info') => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`
    setToasts((prev) => [...prev.slice(-3), { id, message, type }])
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, 3800)
  }, [])

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const apiBase = (settings?.apiUrl || DEFAULT_SETTINGS.apiUrl).replace(/\/$/, '')

  const refreshProjects = useCallback(async () => {
    const token = getStoredToken()
    if (!token) return null
    try {
      const projRes = await fetch(`${apiBase}/projects`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (projRes.ok) {
        const projData = await projRes.json()
        const list = Array.isArray(projData?.projects) ? projData.projects : []
        setProjects(list)
        return list
      }
    } catch {
      // Ignore transient network errors
    }
    return null
  }, [apiBase])

  const fetchUserWorkspace = useCallback(
    async (token) => {
      if (!token) return
      try {
        const [meRes, projRes] = await Promise.all([
          fetch(`${apiBase}/auth/me`, { headers: { Authorization: `Bearer ${token}` } }),
          fetch(`${apiBase}/projects`, { headers: { Authorization: `Bearer ${token}` } }),
        ])
        if (meRes.ok) {
          const meData = await meRes.json()
          if (meData?.user) {
            setUser({
              id: meData.user.id || null,
              name: meData.user.name,
              email: meData.user.email,
              initials: getInitials(meData.user.name),
              plan: meData.user.plan || 'Free',
              avatarUrl: meData.user.avatar_url || '',
              provider: meData.user.provider || 'local',
            })
            setRecentAuthLogs(Array.isArray(meData.recent_activity) ? meData.recent_activity : [])
          }
        }
        if (projRes.ok) {
          const projData = await projRes.json()
          setProjects(Array.isArray(projData?.projects) ? projData.projects : [])
        }
      } catch {
        // Ignore transient network errors
      }
    },
    [apiBase]
  )

  const applyAuthenticatedSession = useCallback(
    (userData, token, rememberMe = true) => {
      // Reset previous user workspace state immediately before switching accounts
      try {
        sessionStorage.removeItem('mimic_explicit_logout')
      } catch {
        // Ignore storage error
      }
      setProjects([])
      setNotifications([])
      setRecentAuthLogs([])
      setSelectedVideo(null)
      setActiveJob(INITIAL_JOB)

      storeSessionToken(token, rememberMe)
      setUser({
        id: userData.id || null,
        name: userData.name || 'Creator',
        email: userData.email || '',
        initials: getInitials(userData.name),
        plan: userData.plan || 'Free',
        avatarUrl: userData.avatar_url || '',
        provider: userData.provider || 'local',
      })
      setIsAuthenticated(true)
      fetchUserWorkspace(token)
    },
    [fetchUserWorkspace]
  )

  const refreshAuthConfig = useCallback(async () => {
    try {
      const res = await fetch(`${apiBase}/auth/config`)
      if (!res.ok) return null
      const data = await res.json()
      const clientId = (data.google_client_id || ENV_GOOGLE_CLIENT_ID || '').trim()
      const cfg = {
        database: data.database || 'postgresql',
        dbHost: data.db_host || '127.0.0.1',
        dbPort: Number(data.db_port || 5432),
        dbName: data.db_name || 'mimic',
        dbReady: Boolean(data.db_ready),
        dbError: data.db_error || '',
        googleEnabled: Boolean(clientId),
        googleClientId: clientId,
        usersCount: Number(data.users_count || 0),
      }
      setAuthConfig(cfg)
      return cfg
    } catch {
      return null
    }
  }, [apiBase])

  useEffect(() => {
    let active = true

    async function bootstrapAuth() {
      await refreshAuthConfig()
      const token = getStoredToken()
      if (!token) {
        clearSessionStorage()
        if (active) {
          setUser(EMPTY_USER)
          setProjects([])
          setNotifications([])
          setAuthLoading(false)
        }
        return
      }

      try {
        const res = await fetch(`${apiBase}/auth/me`, {
          headers: { Authorization: `Bearer ${token}` },
        })
        if (!active) return
        if (res.ok) {
          const data = await res.json()
          if (data?.user) {
            setUser({
              id: data.user.id || null,
              name: data.user.name,
              email: data.user.email,
              initials: getInitials(data.user.name),
              plan: data.user.plan || 'Free',
              avatarUrl: data.user.avatar_url || '',
              provider: data.user.provider || 'local',
            })
            setRecentAuthLogs(Array.isArray(data.recent_activity) ? data.recent_activity : [])
            setIsAuthenticated(true)

            const projRes = await fetch(`${apiBase}/projects`, {
              headers: { Authorization: `Bearer ${token}` },
            })
            if (active && projRes.ok) {
              const projData = await projRes.json()
              setProjects(Array.isArray(projData?.projects) ? projData.projects : [])
            }
          }
        } else if (res.status === 401) {
          clearSessionStorage()
          setIsAuthenticated(false)
          setUser(EMPTY_USER)
          setProjects([])
          setNotifications([])
          setRecentAuthLogs([])
        }
      } catch {
        // Keep current state cleanly if backend is restarting momentarily
      } finally {
        if (active) setAuthLoading(false)
      }
    }

    bootstrapAuth()
    return () => {
      active = false
    }
  }, [apiBase, refreshAuthConfig])

  const updateUserProfile = useCallback(async (updates) => {
    setUser((prev) => {
      const next = { ...prev, ...updates }
      if (updates.name && !updates.initials) {
        next.initials = getInitials(updates.name)
      }
      return next
    })
    const token = getStoredToken()
    if (!token) return { ok: false }
    try {
      const res = await fetch(`${apiBase}/auth/profile`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          name: updates.name,
          email: updates.email,
          plan: updates.plan,
        }),
      })
      if (res.ok) {
        const data = await res.json()
        if (data?.user) {
          setUser((prev) => ({
            ...prev,
            name: data.user.name,
            email: data.user.email,
            initials: getInitials(data.user.name),
            plan: data.user.plan || 'Free',
          }))
        }
        return { ok: true }
      }
    } catch {
      // Ignored cleanly
    }
    return { ok: false }
  }, [apiBase])

  const loginWithCredentials = useCallback(async ({ email, password, rememberMe = true }) => {
    const cleanEmail = String(email || '').trim().toLowerCase()
    const rawPass = String(password || '')
    const fieldErrors = {}

    if (!cleanEmail) {
      fieldErrors.email = 'Email address is required.'
    } else if (!EMAIL_REGEX.test(cleanEmail)) {
      fieldErrors.email = 'Enter a valid email address (e.g. name@example.com).'
    }

    if (!rawPass) {
      fieldErrors.password = 'Password is required.'
    } else if (rawPass.length < 6) {
      fieldErrors.password = 'Password must be at least 6 characters.'
    }

    if (Object.keys(fieldErrors).length > 0) {
      return { ok: false, fieldErrors, error: Object.values(fieldErrors).join(' ') }
    }

    try {
      const res = await fetch(`${apiBase}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: cleanEmail, password: rawPass, remember_me: rememberMe }),
      })
      const data = await res.json()
      if (!res.ok || !data.ok) {
        return {
          ok: false,
          fieldErrors: data.fieldErrors || {},
          error: data.error || 'Unable to log in with these credentials.',
        }
      }

      applyAuthenticatedSession(data.user, data.token, rememberMe)
      refreshAuthConfig()
      return { ok: true, name: data.user.name }
    } catch {
      return {
        ok: false,
        fieldErrors: {},
        error: 'Database server is unreachable at http://127.0.0.1:8000. Ensure FastAPI is running.',
      }
    }
  }, [apiBase, applyAuthenticatedSession, refreshAuthConfig])

  const signupWithCredentials = useCallback(async ({ name, email, password, confirmPassword }) => {
    const cleanName = String(name || '').trim()
    const cleanEmail = String(email || '').trim().toLowerCase()
    const rawPass = String(password || '')
    const rawConfirm = String(confirmPassword || '')
    const fieldErrors = {}

    if (cleanName.length < 2) {
      fieldErrors.name = 'Full name is required (at least 2 characters).'
    }
    if (!cleanEmail) {
      fieldErrors.email = 'Email address is required.'
    } else if (!EMAIL_REGEX.test(cleanEmail)) {
      fieldErrors.email = 'Enter a valid email address (e.g. name@example.com).'
    }
    if (!rawPass) {
      fieldErrors.password = 'Password is required.'
    } else if (rawPass.length < 6) {
      fieldErrors.password = 'Password must be at least 6 characters.'
    }
    if (!rawConfirm) {
      fieldErrors.confirmPassword = 'Please confirm your password.'
    } else if (rawPass !== rawConfirm) {
      fieldErrors.confirmPassword = 'Passwords do not match.'
    }

    if (Object.keys(fieldErrors).length > 0) {
      return { ok: false, fieldErrors, error: Object.values(fieldErrors).join(' ') }
    }

    try {
      const res = await fetch(`${apiBase}/auth/signup`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: cleanName,
          email: cleanEmail,
          password: rawPass,
          confirm_password: rawConfirm,
        }),
      })
      const data = await res.json()
      if (!res.ok || !data.ok) {
        return {
          ok: false,
          fieldErrors: data.fieldErrors || {},
          error: data.error || 'Could not create PostgreSQL account.',
        }
      }

      applyAuthenticatedSession(data.user, data.token, true)
      refreshAuthConfig()
      return { ok: true, name: data.user.name }
    } catch {
      return {
        ok: false,
        fieldErrors: {},
        error: 'Database server is unreachable at http://127.0.0.1:8000. Ensure FastAPI is running.',
      }
    }
  }, [apiBase, applyAuthenticatedSession, refreshAuthConfig])

  const loginWithGoogleCredential = useCallback(async (credential, rememberMe = true) => {
    try {
      const res = await fetch(`${apiBase}/auth/google`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ credential, remember_me: rememberMe }),
      })
      const data = await res.json()
      if (!res.ok || !data.ok) {
        return {
          ok: false,
          error: data.error || 'Google authentication failed.',
        }
      }

      applyAuthenticatedSession(data.user, data.token, rememberMe)
      refreshAuthConfig()
      return { ok: true, name: data.user.name, isNew: Boolean(data.is_new) }
    } catch {
      return {
        ok: false,
        error: 'Database server is unreachable at http://127.0.0.1:8000.',
      }
    }
  }, [apiBase, applyAuthenticatedSession, refreshAuthConfig])

  const configureGoogleClientId = useCallback(async (clientId) => {
    try {
      const res = await fetch(`${apiBase}/auth/config/google`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client_id: String(clientId || '').trim() }),
      })
      const data = await res.json()
      if (!res.ok || !data.ok) {
        return { ok: false, error: data.error || 'Invalid Google Client ID.' }
      }
      await refreshAuthConfig()
      return { ok: true, googleClientId: data.google_client_id }
    } catch {
      return { ok: false, error: 'Database server unreachable while saving Google Client ID.' }
    }
  }, [apiBase, refreshAuthConfig])

  const logout = useCallback(() => {
    const token = getStoredToken()
    if (token) {
      fetch(`${apiBase}/auth/logout`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      }).catch(() => {})
    }
    setIsAuthenticated(false)
    setUser(EMPTY_USER)
    setProjects([])
    setNotifications([])
    setRecentAuthLogs([])
    setSelectedVideo(null)
    setActiveJob(INITIAL_JOB)
    clearSessionStorage()
  }, [apiBase])

  const addProject = useCallback(async (project, alreadyPersisted = false) => {
    let saved = {
      id: project.id || `proj-${Date.now()}`,
      timeAgo: project.timeAgo || 'Just now',
      status: project.status || 'completed',
      duration: project.duration || '0:08',
      theme: project.theme || 'walking',
      preset: project.preset || 'walking',
      ...project,
    }

    if (!alreadyPersisted) {
      const token = getStoredToken()
      if (token) {
        try {
          const res = await fetch(`${apiBase}/projects`, {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              Authorization: `Bearer ${token}`,
            },
            body: JSON.stringify({
              title: saved.title || 'Untitled Project',
              description: saved.foley_prompt || saved.action || '',
              status: saved.status || 'completed',
              theme: saved.theme || 'walking',
              action: saved.action || '',
              confidence: saved.confidence,
              foley_prompt: saved.foley_prompt || '',
              output_video: saved.output_video || null,
            }),
          })
          if (res.ok) {
            const data = await res.json()
            if (data?.project) {
              saved = { ...saved, ...data.project }
            }
          }
        } catch {
          // Fallback to local state if unreachable
        }
      }
    }

    setProjects((prev) => [saved, ...prev.filter((p) => p.id !== saved.id)])
    setNotifications((prev) => [
      {
        id: `n-${Date.now()}`,
        title: `${saved.title} Complete`,
        message: `Detected "${saved.action}" (${saved.confidence}% confidence).`,
        time: 'Just now',
        unread: true,
      },
      ...prev,
    ])
    return saved
  }, [apiBase])

  const deleteProject = useCallback(async (id) => {
    setProjects((prev) => prev.filter((p) => p.id !== id))
    const token = getStoredToken()
    if (token && Number.isFinite(Number(id))) {
      try {
        await fetch(`${apiBase}/projects/${id}`, {
          method: 'DELETE',
          headers: { Authorization: `Bearer ${token}` },
        })
      } catch {
        // Ignore transient network errors
      }
    }
    showToast('Project removed from your PostgreSQL workspace.', 'info')
  }, [apiBase, showToast])

  const markNotificationsRead = useCallback(() => {
    setNotifications((prev) => prev.map((n) => ({ ...n, unread: false })))
  }, [])

  const resetDemoProjects = useCallback(async () => {
    const token = getStoredToken()
    if (token) {
      try {
        const res = await fetch(`${apiBase}/projects/seed-samples`, {
          method: 'POST',
          headers: { Authorization: `Bearer ${token}` },
        })
        if (res.ok) {
          const data = await res.json()
          if (Array.isArray(data?.projects)) {
            setProjects(data.projects)
            showToast('Sample demo projects saved to your PostgreSQL account.', 'success')
            return
          }
        }
      } catch {
        // Fallback below
      }
    }
    setProjects(DEFAULT_PROJECTS)
    showToast('Workspace demo projects loaded.', 'success')
  }, [apiBase, showToast])

  const selectVideoFile = useCallback((file) => {
    if (selectedUrlRef.current) {
      URL.revokeObjectURL(selectedUrlRef.current)
      selectedUrlRef.current = null
    }
    if (!file) {
      setSelectedVideo(null)
      return null
    }
    const url = URL.createObjectURL(file)
    selectedUrlRef.current = url
    const entry = {
      file,
      url,
      name: file.name,
      size: file.size,
    }
    setSelectedVideo(entry)
    setActiveJob((prev) =>
      prev.status === 'uploading' || prev.status === 'processing' ? prev : INITIAL_JOB
    )
    return entry
  }, [])

  const resetActiveJob = useCallback(() => {
    setActiveJob(INITIAL_JOB)
  }, [])

  const acknowledgeJob = useCallback(() => {
    setActiveJob((prev) => ({ ...prev, acknowledged: true }))
  }, [])

  const uploadFileWithProgress = useCallback((url, formData, authToken, onProgress) => {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', url)
      if (authToken) {
        xhr.setRequestHeader('Authorization', `Bearer ${authToken}`)
      }
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && ev.total > 0) {
          onProgress(ev.loaded, ev.total)
        }
      }
      xhr.onload = () => {
        let parsed
        try {
          parsed = JSON.parse(xhr.responseText || '{}')
        } catch {
          parsed = {}
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(parsed)
        } else {
          reject(new Error(parsed.detail || parsed.error || `Upload failed (HTTP ${xhr.status})`))
        }
      }
      xhr.onerror = () => {
        reject(new Error('Network error while uploading video to FastAPI backend.'))
      }
      xhr.send(formData)
    })
  }, [])

  const startUploadAndProcess = useCallback(async (videoEntry, customPrompt = '', preserveOriginalAudio = true) => {
    const entry = videoEntry || selectedVideo
    if (!entry?.file) {
      showToast('Please select a video first.', 'error')
      return null
    }

    const currentApiBase = (settings?.apiUrl || 'http://127.0.0.1:8000').replace(/\/$/, '')
    const formData = new FormData()
    formData.append('file', entry.file)

    setActiveJob({
      status: 'uploading',
      fileName: entry.name,
      fileSize: entry.size,
      localPreviewUrl: entry.url,
      progress: 0,
      uploadedBytes: 0,
      totalBytes: entry.size || 0,
      stageIndex: 0,
      startedAt: Date.now(),
      statusMessage: 'Uploading video file to MIMIC backend...',
      errorMessage: '',
      resultData: null,
      acknowledged: false,
    })

    try {
      const authToken = getStoredToken()
      // STEP 1: Real XHR file upload with byte-level progress
      const uploadData = await uploadFileWithProgress(
        `${currentApiBase}/upload`,
        formData,
        authToken,
        (loaded, total) => {
          const pct = Math.min(100, Math.round((loaded / total) * 100))
          setActiveJob((prev) => ({
            ...prev,
            progress: pct,
            uploadedBytes: loaded,
            totalBytes: total,
            statusMessage: `Uploading video file (${pct}%)...`,
          }))
        }
      )

      // STEP 2: Real backend inference & Foley generation (honest indeterminate state)
      setActiveJob((prev) => ({
        ...prev,
        status: 'processing',
        progress: 100,
        uploadedBytes: prev.totalBytes || entry.size || 0,
        stageIndex: 1,
        startedAt: Date.now(),
        statusMessage: 'Analysing visual events with R3D-18 / YOLOv8n and generating Foley audio...',
      }))

      const processUrl = new URL(`${currentApiBase}/process/${uploadData.filename}`)
      processUrl.searchParams.set('preserve_original_audio', preserveOriginalAudio ? 'true' : 'false')
      if (customPrompt && customPrompt.trim()) {
        processUrl.searchParams.set('prompt', customPrompt.trim())
      }

      const processResponse = await fetch(processUrl.toString(), {
        method: 'POST',
        headers: authToken ? { Authorization: `Bearer ${authToken}` } : {},
      })
      const processData = await processResponse.json()
      if (!processResponse.ok) {
        throw new Error(processData.detail || 'Processing failed on backend.')
      }

      const title = entry.name.replace(/\.[^/.]+$/, '')
      const fullResult = {
        ...processData,
        id: processData.project?.id ?? processData.id ?? null,
        title,
        localPreviewUrl: entry.url,
      }

      const actionLower = (processData.action || '').toLowerCase()
      const inferredTheme =
        actionLower.includes('ball') || actionLower.includes('kick') || actionLower.includes('soccer') || actionLower.includes('basketball')
          ? 'soccer'
          : actionLower.includes('car') || actionLower.includes('vehicle') || actionLower.includes('driv') || actionLower.includes('motor')
            ? 'car'
            : actionLower.includes('door')
              ? 'door'
              : actionLower.includes('rain') || actionLower.includes('water')
                ? 'rain'
                : 'walking'

      if (processData.project) {
        addProject(
          {
            ...processData.project,
            title,
          },
          true
        )
      } else {
        addProject({
          title,
          action: processData.action,
          confidence: processData.confidence,
          foley_prompt: processData.foley_prompt,
          output_video: processData.output_video,
          status: 'completed',
          theme: inferredTheme,
        })
      }

      setActiveJob((prev) => ({
        ...prev,
        status: 'completed',
        progress: 100,
        stageIndex: 2,
        statusMessage: 'Completed visual analysis and synchronized audio render.',
        resultData: fullResult,
        acknowledged: false,
      }))

      showToast(`Foley audio ready for "${entry.name}"!`, 'success')
      return fullResult
    } catch (error) {
      const msg = error?.message || 'Unable to reach MIMIC backend server.'
      setActiveJob((prev) => ({
        ...prev,
        status: 'error',
        progress: 0,
        statusMessage: '',
        errorMessage: msg,
      }))
      showToast(`Processing failed: ${msg}`, 'error')
      return null
    }
  }, [selectedVideo, settings, uploadFileWithProgress, addProject, showToast])

  const startDemoProcess = useCallback((videoEntry = null) => {
    const entry = videoEntry || selectedVideo
    const fileName = entry?.name || 'Sample Soccer Kick Clip.mp4'
    const title = fileName.replace(/\.[^/.]+$/, '')

    const demoResult = {
      title,
      action: 'Kicking Soccer Ball (Sample Preview)',
      confidence: 88.6,
      foley_prompt: 'Sample offline synthesizer preview — upload a real video to run R3D-18 + FoleyCrafter inference.',
      output_video: null,
      localPreviewUrl: entry?.url || null,
      preset: 'kick',
      theme: 'soccer',
    }
    setActiveJob({
      status: 'completed',
      fileName,
      fileSize: entry?.size || 0,
      localPreviewUrl: entry?.url || null,
      progress: 100,
      uploadedBytes: 0,
      totalBytes: 0,
      stageIndex: 2,
      startedAt: Date.now(),
      statusMessage: 'Opened interactive sample demo preview.',
      errorMessage: '',
      resultData: demoResult,
      acknowledged: false,
    })
    showToast(`Opened sample preview for "${title}".`, 'info')
  }, [selectedVideo, showToast])

  const stats = useMemo(() => {
    const total = projects.length
    const completed = projects.filter((p) => p.status === 'completed').length
    const processing = projects.filter((p) => p.status === 'processing').length
    const successRate = total > 0 ? Math.round(((completed + processing) / total) * 100) : 100
    return { total, completed, processing, successRate }
  }, [projects])

  const value = {
    isAuthenticated,
    authLoading,
    authConfig,
    recentAuthLogs,
    refreshAuthConfig,
    loginWithCredentials,
    signupWithCredentials,
    loginWithGoogleCredential,
    configureGoogleClientId,
    logout,
    user,
    updateUserProfile,
    projects,
    addProject,
    deleteProject,
    refreshProjects,
    resetDemoProjects,
    apiBase,
    getAuthToken: getStoredToken,
    stats,
    settings,
    setSettings,
    notifications,
    markNotificationsRead,
    toasts,
    showToast,
    dismissToast,
    upgradeModalOpen,
    setUpgradeModalOpen,
    demoModalOpen,
    setDemoModalOpen,
    selectedVideo,
    selectVideoFile,
    activeJob,
    startUploadAndProcess,
    startDemoProcess,
    resetActiveJob,
    acknowledgeJob,
  }

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}
