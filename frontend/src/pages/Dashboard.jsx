import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useApp } from '../context/useApp'
import AppShell from '../components/AppShell'
import AnimatedCounter from '../components/AnimatedCounter'
import ProjectThumb from '../components/ProjectThumb'
import SoundWaveform from '../components/SoundWaveform'
import { EmptyState, StatusBadge } from '../components/ui/Primitives'
import {
  IconArrowRight,
  IconCheck,
  IconClock,
  IconFolder,
  IconMoreVertical,
  IconPlay,
  IconPlus,
  IconSliders,
  IconStar,
  IconTrash,
  IconUploadCloud,
} from '../components/Icons'
import './Dashboard.css'

export default function Dashboard() {
  const navigate = useNavigate()
  const { user, projects, stats, apiBase, deleteProject } = useApp()
  const [openMenuId, setOpenMenuId] = useState(null)

  const firstName = (user?.name || 'Creator').split(' ')[0]
  const recentProjects = projects.slice(0, 4)
  const historyRows = useMemo(() => projects.slice(0, 8), [projects])

  useEffect(() => {
    if (!openMenuId) return undefined
    function closeMenu() {
      setOpenMenuId(null)
    }
    document.addEventListener('click', closeMenu)
    return () => document.removeEventListener('click', closeMenu)
  }, [openMenuId])

  function openProjectResult(project) {
    setOpenMenuId(null)
    navigate('/result', { state: project })
  }

  function openProjectStudio(project) {
    setOpenMenuId(null)
    navigate('/studio', { state: project })
  }

  return (
    <AppShell
      pageTitle={`Welcome back, ${firstName}`}
      subtitle={`${user?.plan || 'Free'} Plan • ${projects.length} project${projects.length === 1 ? '' : 's'} synced to your workspace`}
    >
      {/* 4 Crisp Workspace Metrics */}
      <section className="kpi-grid anim-up">
        <div className="kpi-card glass-panel glass-panel-hover">
          <div className="kpi-icon kpi-purple">
            <IconFolder size={17} />
          </div>
          <div className="kpi-body">
            <div className="kpi-val-row">
              <strong><AnimatedCounter value={stats.total} /></strong>
            </div>
            <span className="kpi-label">Total Projects</span>
          </div>
        </div>

        <div className="kpi-card glass-panel glass-panel-hover">
          <div className="kpi-icon kpi-emerald">
            <IconCheck size={17} />
          </div>
          <div className="kpi-body">
            <div className="kpi-val-row">
              <strong><AnimatedCounter value={stats.completed} /></strong>
            </div>
            <span className="kpi-label">Completed Renders</span>
          </div>
        </div>

        <div className="kpi-card glass-panel glass-panel-hover">
          <div className="kpi-icon kpi-amber">
            <IconClock size={17} />
          </div>
          <div className="kpi-body">
            <div className="kpi-val-row">
              <strong><AnimatedCounter value={stats.processing} /></strong>
            </div>
            <span className="kpi-label">In Queue</span>
          </div>
        </div>

        <div className="kpi-card glass-panel glass-panel-hover">
          <div className="kpi-icon kpi-slate">
            <IconStar size={16} />
          </div>
          <div className="kpi-body">
            <div className="kpi-val-row">
              <strong><AnimatedCounter value={stats.successRate} suffix="%" /></strong>
            </div>
            <span className="kpi-label">Completion Rate</span>
          </div>
        </div>
      </section>

      {/* Create New Project Banner */}
      <section className="start-banner glass-panel anim-up delay-1">
        <div className="start-banner-left">
          <span className="banner-eyebrow">NEW PROJECT</span>
          <h2>Create an AI Foley soundtrack from video</h2>
          <p>
            Upload an MP4, MOV, or AVI clip. MIMIC analyses visual actions across time, synthesizes event-specific Foley audio with FoleyCrafter, and muxes a 48kHz mix.
          </p>
          <div className="banner-actions">
            <Link to="/upload" className="btn-glow start-upload-btn">
              <IconPlus size={15} /> Create New Project
            </Link>
            <Link to="/studio" className="btn-glass">
              <IconSliders size={15} /> Open Edit Studio
            </Link>
          </div>
        </div>

        <div className="start-banner-panel">
          <div className="banner-panel-head">
            <span>Foley Pipeline Status</span>
            <StatusBadge tone="success" dot>Ready</StatusBadge>
          </div>
          <SoundWaveform bars={28} height={44} active={false} />
          <div className="banner-panel-foot">
            <span>R3D-18 + YOLOv8n + FoleyCrafter</span>
            <span>48kHz FFmpeg Mix</span>
          </div>
        </div>
      </section>

      {/* Recent Projects */}
      <section className="recent-wrap anim-up delay-2">
        <div className="recent-head">
          <h2>Recent Projects</h2>
          <Link to="/projects" className="view-all-link">
            View all projects <IconArrowRight size={14} />
          </Link>
        </div>

        {recentProjects.length === 0 ? (
          <EmptyState
            icon={<IconUploadCloud size={24} />}
            title="No video projects yet"
            description="Upload your first silent or ambient clip to run action analysis, generate synchronized Foley audio, and edit tracks in Studio."
            actions={
              <Link to="/upload" className="btn-glow">
                <IconPlus size={14} /> Create New Project
              </Link>
            }
          />
        ) : (
          <div className="recent-grid">
            {recentProjects.map((project, idx) => {
              const eventCount = Array.isArray(project.event_timeline) ? project.event_timeline.length : 0
              return (
                <div
                  key={project.id}
                  className="project-card glass-panel glass-panel-hover anim-up"
                  style={{ animationDelay: `${0.04 * (idx + 1)}s` }}
                >
                  <div
                    className="project-card-thumb"
                    onClick={() => openProjectResult(project)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') openProjectResult(project)
                    }}
                  >
                    <ProjectThumb
                      theme={project.theme || 'walking'}
                      videoSrc={project.output_video ? `${apiBase}${project.output_video}` : null}
                      animateOnHover
                    />
                    <span className={`proj-status-pill ${project.status}`}>
                      {project.status === 'completed' ? 'Ready' : 'Queued'}
                    </span>
                    {eventCount > 1 && (
                      <span className="proj-events-chip">{eventCount} events</span>
                    )}
                  </div>

                  <div className="project-card-foot">
                    <div className="project-meta" onClick={() => openProjectResult(project)}>
                      <h3 title={project.title}>{project.title}</h3>
                      <span className="project-sub-line">
                        {project.action || 'Processed clip'} • {project.timeAgo}
                      </span>
                    </div>

                    <div
                      className="project-menu-wrap"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <button
                        type="button"
                        className="project-more-btn"
                        onClick={() =>
                          setOpenMenuId((cur) => (cur === project.id ? null : project.id))
                        }
                        aria-label={`Actions for ${project.title}`}
                        aria-expanded={openMenuId === project.id}
                      >
                        <IconMoreVertical size={15} />
                      </button>

                      {openMenuId === project.id && (
                        <div className="project-dropdown anim-up">
                          <button type="button" onClick={() => openProjectResult(project)}>
                            <IconPlay size={13} /> Open Result
                          </button>
                          <button type="button" onClick={() => openProjectStudio(project)}>
                            <IconSliders size={13} /> Edit Studio
                          </button>
                          <button
                            type="button"
                            className="danger"
                            onClick={() => {
                              setOpenMenuId(null)
                              deleteProject(project.id)
                            }}
                          >
                            <IconTrash size={13} /> Delete
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      {/* Processing History Table */}
      <section className="history-wrap anim-up delay-3">
        <div className="recent-head">
          <h2>Processing History</h2>
          {projects.length > 0 && (
            <span className="history-count-label">
              Showing latest {historyRows.length} of {projects.length}
            </span>
          )}
        </div>

        {historyRows.length === 0 ? (
          <div className="history-empty glass-panel">
            <span>Processing records from your uploads and renders will appear here automatically.</span>
          </div>
        ) : (
          <div className="history-table-card glass-panel">
            <div className="history-table-scroll">
              <table className="history-table">
                <thead>
                  <tr>
                    <th>Project</th>
                    <th>Detected Action</th>
                    <th>Confidence</th>
                    <th>Events / Mode</th>
                    <th>Status</th>
                    <th>Updated</th>
                    <th className="th-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {historyRows.map((proj) => {
                    const eventsCount = Array.isArray(proj.event_timeline) ? proj.event_timeline.length : 0
                    const strategy = proj.timeline_strategy || proj.analysis_metadata?.timeline_strategy || ''
                    return (
                      <tr key={proj.id}>
                        <td>
                          <button
                            type="button"
                            className="history-title-btn"
                            onClick={() => openProjectResult(proj)}
                          >
                            {proj.title}
                          </button>
                        </td>
                        <td className="td-action">{proj.action || '—'}</td>
                        <td className="td-num">
                          {proj.confidence != null ? `${Number(proj.confidence).toFixed(1)}%` : '—'}
                        </td>
                        <td className="td-mode">
                          {eventsCount > 0
                            ? `${eventsCount} event${eventsCount > 1 ? 's' : ''}`
                            : strategy
                              ? strategy.replace(/_/g, ' ')
                              : 'Single clip'}
                        </td>
                        <td>
                          <StatusBadge tone={proj.status === 'completed' ? 'success' : 'warning'}>
                            {proj.status === 'completed' ? 'Completed' : 'Processing'}
                          </StatusBadge>
                        </td>
                        <td className="td-muted">{proj.timeAgo || 'Recently'}</td>
                        <td className="th-right">
                          <div className="history-row-actions">
                            <button
                              type="button"
                              className="history-act-btn"
                              onClick={() => openProjectResult(proj)}
                            >
                              Result
                            </button>
                            <button
                              type="button"
                              className="history-act-btn is-purple"
                              onClick={() => openProjectStudio(proj)}
                            >
                              Studio
                            </button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>
    </AppShell>
  )
}
