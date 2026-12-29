import * as echarts from 'echarts/core'
import { BarChart, CandlestickChart, CustomChart, HeatmapChart, LineChart, ScatterChart } from 'echarts/charts'
import {
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
  VisualMapComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  BarChart,
  CandlestickChart,
  CustomChart,
  HeatmapChart,
  LineChart,
  ScatterChart,
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
])

export { echarts }

export const INK = '#0f172a'
export const BODY = '#334155'
export const MUTED = '#64748b'
export const FAINT = '#94a3b8'
export const LINE = '#e2e8f0'
export const ACCENT = '#3a4fd7'
export const UP = '#16a34a'
export const DOWN = '#dc2626'
export const FONT = "'IBM Plex Sans', system-ui, -apple-system, 'Segoe UI', sans-serif"

export const tooltipBase = {
  backgroundColor: '#ffffff',
  borderColor: LINE,
  borderWidth: 1,
  padding: 0,
  confine: true,
  textStyle: { color: INK, fontFamily: FONT, fontSize: 12 },
  extraCssText: 'box-shadow:0 8px 28px rgba(15,23,42,.12);border-radius:10px;',
}
