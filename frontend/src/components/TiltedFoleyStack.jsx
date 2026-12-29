import { useState } from 'react'
import './TiltedFoleyStack.css'

const ENGINE_STACK = [
  {
    code: 'STAGE 1 // R3D-18 & YOLOv8n',
    title: 'Multi-Window Action & Object Understanding',
    detail: 'Evaluates sliding video windows alongside tracked object states, motion intensity, and genuine prediction uncertainty.',
  },
  {
    code: 'STAGE 2 // TEMPORAL TIMELINE',
    title: 'Event & Boundary Segmentation',
    detail: 'Detects continuous ambience vs. discrete action intervals, repeated peaks, and low-confidence quiet pauses.',
  },
  {
    code: 'STAGE 3 // CONTEXT PROMPTING',
    title: 'Dynamic Acoustic Prompt Synthesis',
    detail: 'Constructs Foley prompts from grounded objects, kinematics, and surface cues — avoiding fabricated off-screen sounds.',
  },
  {
    code: 'STAGE 4 // FOLEYCRAFTER GPU',
    title: 'Semantic & Temporal Conditioning',
    detail: 'Applies action-calibrated guidance and temporal ControlNet onset alignment inside a memory-bounded warm CUDA worker.',
  },
  {
    code: 'STAGE 5 // FFMPEG & POSTGRES',
    title: '48kHz Multi-Event Mix & Edit Studio',
    detail: 'Positions per-event stems with adelay, fades, peak limiting, and original-audio blending, editable across 4+ tracks.',
  },
]

export default function TiltedFoleyStack() {
  const [selected, setSelected] = useState(0)

  return (
    <div className="tilted-stack-wrap">
      <div className="stack-detail-pane">
        <div className="stack-active-card">
          <small>{ENGINE_STACK[selected].code}</small>
          <h3>{ENGINE_STACK[selected].title}</h3>
          <p>{ENGINE_STACK[selected].detail}</p>
        </div>
      </div>

      <div className="stack-3d-column">
        {ENGINE_STACK.map((row, idx) => {
          const isSel = selected === idx
          return (
            <button
              key={row.title}
              type="button"
              className={`stack-3d-row ${isSel ? 'is-selected' : ''}`}
              onMouseEnter={() => setSelected(idx)}
              onClick={() => setSelected(idx)}
            >
              <span className="row-title">{row.title}</span>
              <span className="row-code">{row.code}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}
