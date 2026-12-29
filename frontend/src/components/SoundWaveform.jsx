import { useMemo } from 'react'
import './SoundWaveform.css'

export default function SoundWaveform({
  bars = 48,
  peaks = null,
  active = true,
  animate = true,
  height = 72,
  progress = null,
  volume = 1,
  fadeIn = false,
  fadeOut = false,
  fadeInRatio = 0.22,
  fadeOutRatio = 0.22,
  colorVariant = 'purple',
  onSeek = null,
}) {
  const heights = useMemo(() => {
    const hasRealPeaks = Array.isArray(peaks) && peaks.length > 0
    return Array.from({ length: bars }, (_, i) => {
      let baseHeight
      if (hasRealPeaks) {
        const startIdx = Math.floor((i / bars) * peaks.length)
        const endIdx = Math.max(startIdx + 1, Math.floor(((i + 1) / bars) * peaks.length))
        let peakMax = 0
        for (let idx = startIdx; idx < endIdx && idx < peaks.length; idx += 1) {
          if (peaks[idx] > peakMax) peakMax = peaks[idx]
        }
        baseHeight = Math.max(8, Math.min(98, peakMax * 96))
      } else {
        const waveA = Math.sin(i * 0.45) * 28
        const waveB = Math.cos(i * 1.15) * 18
        baseHeight = Math.max(16, Math.min(96, 46 + waveA + waveB))
      }

      let envelope = 1
      const fadeInBins = Math.max(1, Math.floor(bars * fadeInRatio))
      const fadeOutBins = Math.max(1, Math.floor(bars * fadeOutRatio))
      if (fadeIn && i < fadeInBins) {
        envelope *= (i + 1) / fadeInBins
      }
      if (fadeOut && i > bars - 1 - fadeOutBins) {
        const tail = Math.max(0.1, bars - i)
        envelope *= Math.min(1, tail / fadeOutBins)
      }
      return Math.max(6, Math.min(100, Math.round(baseHeight * envelope * Math.max(0.12, volume))))
    })
  }, [bars, peaks, volume, fadeIn, fadeOut, fadeInRatio, fadeOutRatio])

  function handleClick(e) {
    if (!onSeek) return
    const rect = e.currentTarget.getBoundingClientRect()
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
    onSeek(ratio)
  }

  const shouldAnimate = active && animate

  return (
    <div
      className={`sound-waveform ${shouldAnimate ? 'is-active' : animate ? 'is-paused' : 'is-static'} variant-${colorVariant} ${onSeek ? 'is-clickable' : ''}`}
      style={{ height: `${height}px` }}
      onClick={handleClick}
    >
      {heights.map((h, i) => {
        const barRatio = i / bars
        const isPlayed = progress !== null ? barRatio <= progress : true
        return (
          <span
            key={i}
            className={`sw-bar ${isPlayed ? 'is-played' : 'is-unplayed'}`}
            style={{
              height: `${h}%`,
              animationDelay: shouldAnimate ? `${(i % 10) * 0.09}s` : undefined,
            }}
          />
        )
      })}
    </div>
  )
}
