import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AppProvider } from './context/AppContext'
import { useApp } from './context/useApp'
import ToastContainer from './components/ToastContainer'
import Home from './pages/Home'
import Login from './pages/Login'
import Signup from './pages/Signup'
import Dashboard from './pages/Dashboard'
import Upload from './pages/Upload'
import Result from './pages/Result'
import Studio from './pages/Studio'
import Projects from './pages/Projects'
import Settings from './pages/Settings'

function AuthGateLoader() {
  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'grid',
        placeItems: 'center',
        background: '#050510',
        color: '#c4b5fd',
        fontSize: '14px',
        letterSpacing: '0.02em',
      }}
    >
      Verifying session...
    </div>
  )
}

function ProtectedRoute({ children }) {
  const { isAuthenticated, authLoading } = useApp()
  const location = useLocation()

  if (authLoading) {
    return <AuthGateLoader />
  }
  if (!isAuthenticated) {
    let explicitLogout = false
    try {
      explicitLogout = sessionStorage.getItem('mimic_explicit_logout') === '1'
    } catch {
      // Ignore storage error
    }
    return (
      <Navigate
        to="/login"
        replace
        state={explicitLogout ? undefined : { from: location.pathname }}
      />
    )
  }
  return children
}

function GuestOnlyRoute({ children }) {
  const { isAuthenticated, authLoading } = useApp()
  const location = useLocation()

  if (authLoading) {
    return <AuthGateLoader />
  }
  if (isAuthenticated) {
    const target = location.state?.from || '/dashboard'
    return <Navigate to={target} replace />
  }
  return children
}

function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route
            path="/login"
            element={
              <GuestOnlyRoute>
                <Login />
              </GuestOnlyRoute>
            }
          />
          <Route
            path="/signup"
            element={
              <GuestOnlyRoute>
                <Signup />
              </GuestOnlyRoute>
            }
          />
          <Route
            path="/dashboard"
            element={
              <ProtectedRoute>
                <Dashboard />
              </ProtectedRoute>
            }
          />
          <Route
            path="/upload"
            element={
              <ProtectedRoute>
                <Upload />
              </ProtectedRoute>
            }
          />
          <Route
            path="/result"
            element={
              <ProtectedRoute>
                <Result />
              </ProtectedRoute>
            }
          />
          <Route
            path="/studio"
            element={
              <ProtectedRoute>
                <Studio />
              </ProtectedRoute>
            }
          />
          <Route
            path="/projects"
            element={
              <ProtectedRoute>
                <Projects />
              </ProtectedRoute>
            }
          />
          <Route
            path="/settings"
            element={
              <ProtectedRoute>
                <Settings />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <ToastContainer />
      </BrowserRouter>
    </AppProvider>
  )
}

export default App
