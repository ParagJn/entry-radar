import { forwardRef, useEffect, useImperativeHandle, useRef, type CSSProperties } from 'react'
import type { EChartsType } from 'echarts/core'
import { echarts } from '../echarts'

export interface EChartHandle {
  /** The live chart, or null before mount / after unmount. */
  instance: () => EChartsType | null
}

interface Props {
  option: object
  style?: CSSProperties
  ariaLabel?: string
  /** Called right after the base option is (re)applied, so callers can layer dynamic series on top. */
  onApplied?: (chart: EChartsType) => void
}

/**
 * Minimal ECharts host. The chart is created once, synchronously, with its full option, so it never
 * exists in a half-built state (the previous wrapper made a temporary empty chart first).
 */
const EChart = forwardRef<EChartHandle, Props>(function EChart({ option, style, ariaLabel, onApplied }, ref) {
  const el = useRef<HTMLDivElement>(null)
  const chart = useRef<EChartsType | null>(null)
  const optionRef = useRef(option)
  optionRef.current = option
  const appliedRef = useRef(onApplied)
  appliedRef.current = onApplied
  const mounted = useRef(false)

  useImperativeHandle(ref, () => ({ instance: () => chart.current }), [])

  useEffect(() => {
    const node = el.current
    if (!node) return
    const c = echarts.init(node, undefined, { renderer: 'canvas' })
    chart.current = c
    c.setOption(optionRef.current as never, true)
    appliedRef.current?.(c)
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => c.resize()) : null
    ro?.observe(node)
    return () => {
      ro?.disconnect()
      c.dispose()
      chart.current = null
    }
  }, [])

  // A new option (new dataset) replaces the old one outright.
  useEffect(() => {
    const c = chart.current
    if (!c) return
    if (!mounted.current) {
      mounted.current = true
      return
    }
    c.setOption(option as never, true)
    appliedRef.current?.(c)
  }, [option])

  return <div ref={el} style={style} role="img" aria-label={ariaLabel} />
})

export default EChart
