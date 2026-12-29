import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useApp } from '../context/useApp'
import AppShell from '../components/AppShell'
import ProjectThumb from '../components/ProjectThumb'
import { EmptyState, StatusBadge } from '../components/ui/Primitives'
import {
  IconFolder,
  IconPlay,
  IconPlus,
  IconSearch,
  IconSliders,
  IconTrash,
} from '../components/Icons'
import './Projects.css'

export default function Projects() {
  const navigate = useNavigate()
  const { projects, apiBase, deleteProject } = useApp()
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [viewMode, setViewMode] = useState('grid')

  const filtered = useMemo(() => {
    return projects.filter((p) => {
      const matchesStatus = filter === 'all' || p.status === filter
      const q = query.trim().toLowerCase()
      const matchesQuery =
        !q ||
        (p.title || '').toLowerCase().includes(q) ||
        (p.action || '').toLowerCase().includes(q) ||
        (p.foley_prompt || '').toLowerCase().includes(q)
      return matchesStatus && matchesQuery
    })
  }, [projects, query, filter])

  return (
    <AppShell
      pageTitle="My Projects"
      subtitle="Browse, preview results, and open any project in Edit Studio."
    >
      <div className="projects-toolbar glass-panel anim-up">
        <div className="search-box">
          <IconSearch size={16} />
          <input
            type="text"
            placeholder="Search projects, detected actions, or prompts..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="filter-pills">
          {['all', 'completed', 'processing'].map((key) => (
            <button
              key={key}
              type="button"
              className={`filter-pill ${filter === key ? 'is-active' : ''}`}
              onClick={() => setFilter(key)}
            >
              {key === 'all' ? 'All' : key === 'completed' ? 'Completed' : 'Processing'}
            </button>
          ))}
        </div>

        <div className="view-toggle-group" role="group" aria-label="Projects view mode">
          <button
            type="button"
            className={`view-toggle-btn ${viewMode === 'grid' ? 'is-active' : ''}`}
            onClick={() => setViewMode('grid')}
          >
            Grid
          </button>
          <button
            type="button"
            className={`view-toggle-btn ${viewMode === 'list' ? 'is-active' : ''}`}
            onClick={() => setViewMode('list')}
          >
            List
          </button>
        </div>

        <Link to="/upload" className="btn-glow proj-new-btn">
          <IconPlus size={15} /> New Project
        </Link>
      </div>

      {filtered.length === 0 ? (
        <div className="projects-empty-wrap anim-up">
          <EmptyState
            icon={<IconFolder size={26} />}
            title={projects.length === 0 ? 'No projects in your workspace' : 'No matching projects'}
            description={
              projects.length === 0
                ? 'Upload a video clip to run visual action analysis and generate synchronized Foley audio.'
                : 'Try adjusting your search query or clearing the status filter.'
            }
            actions={
              <Link to="/upload" className="btn-glow">
                <IconPlus size={14} /> Upload Video
              </Link>
            }
          />
        </div>
      ) : viewMode === 'list' ? (
        <div className="projects-list-card glass-panel anim-up">
          {filtered.map((project) => {
            const eventCount = Array.isArray(project.event_timeline) ? project.event_timeline.length : 0
            return (
              <div key={project.id} className="projects-list-row">
                <div
                  className="list-thumb-sm"
                  onClick={() => navigate('/result', { state: project })}
                >
                  <ProjectThumb
                    theme={project.theme || 'walking'}
                    videoSrc={project.output_video ? `${apiBase}${project.output_video}` : null}
                    showPlay={false}
                  />
                </div>
                <div
                  className="list-main-meta"
                  onClick={() => navigate('/result', { state: project })}
                >
                  <div className="list-title-line">
                    <h3>{project.title}</h3>
                    <StatusBadge tone={project.status === 'completed' ? 'success' : 'warning'}>
                      {project.status === 'completed' ? 'Completed' : 'Processing'}
                    </StatusBadge>
                    {eventCount > 1 && <StatusBadge tone="purple">{eventCount} events</StatusBadge>}
                  </div>
                  <p>
                    {project.action || 'Action detected'} • {project.confidence ?? 0}% confidence • {project.timeAgo}
                  </p>
                </div>
                <div className="list-row-actions">
                  <button
                    type="button"
                    className="btn-glass proj-list-btn"
                    onClick={() => navigate('/result', { state: project })}
                  >
                    <IconPlay size={13} /> Result
                  </button>
                  <button
                    type="button"
                    className="btn-glass proj-list-btn"
                    onClick={() => navigate('/studio', { state: project })}
                  >
                    <IconSliders size={13} /> Studio
                  </button>
                  <button
                    type="button"
                    className="proj-del-btn"
                    onClick={() => deleteProject(project.id)}
                    aria-label={`Delete ${project.title}`}
                  >
                    <IconTrash size={14} />
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        <div className="projects-grid">
          {filtered.map((project, idx) => {
            const eventCount = Array.isArray(project.event_timeline) ? project.event_timeline.length : 0
            return (
              <div
                key={project.id}
                className="proj-card glass-panel glass-panel-hover anim-up"
                style={{ animationDelay: `${Math.min(idx * 0.04, 0.3)}s` }}
              >
                <div
                  className="proj-thumb-click"
                  onClick={() => navigate('/result', { state: project })}
                >
                  <ProjectThumb
                    theme={project.theme || 'walking'}
                    videoSrc={project.output_video ? `${apiBase}${project.output_video}` : null}
                    animateOnHover
                  />
                  <span className={`proj-status-pill ${project.status}`}>
                    {project.status === 'completed' ? 'Completed' : 'Processing'}
                  </span>
                  {eventCount > 1 && (
                    <span className="proj-events-chip">{eventCount} events</span>
                  )}
                </div>

                <div className="proj-card-body">
                  <h3 title={project.title}>{project.title}</h3>
                  <p className="proj-action-text">{project.action || 'Action detected'}</p>
                  <div className="proj-meta-row">
                    <span>{project.timeAgo}</span>
                    <span>
                      {project.confidence != null ? `${Number(project.confidence).toFixed(1)}% confidence` : '—'}
                    </span>
                  </div>
                  <div className="proj-card-actions">
                    <button
                      type="button"
                      className="btn-glass proj-act-btn"
                      onClick={() => navigate('/result', { state: project })}
                    >
                      <IconPlay size={13} /> Result
                    </button>
                    <button
                      type="button"
                      className="btn-glass proj-act-btn"
                      onClick={() => navigate('/studio', { state: project })}
                    >
                      <IconSliders size={13} /> Studio
                    </button>
                    <button
                      type="button"
                      className="proj-del-btn"
                      onClick={() => deleteProject(project.id)}
                      aria-label={`Delete ${project.title}`}
                    >
                      <IconTrash size={14} />
                    </button>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </AppShell>
  )
}
