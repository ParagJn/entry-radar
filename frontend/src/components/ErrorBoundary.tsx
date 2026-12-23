import { Component, type ErrorInfo, type ReactNode } from 'react'

interface Props {
  /** Short name of the part of the page, shown in the message. */
  label: string
  children: ReactNode
  /** Changing this value clears a previous error (e.g. a new analysis result). */
  resetKey?: unknown
  /** Replaces the default "analysis finished" explanation, for parts of the app that are not an analysis. */
  detail?: string
  /** When provided (even null), shown instead of the error card. Used by optional extras such as the Coach, which must fail quietly. */
  fallback?: ReactNode
}

interface State {
  error: Error | null
}

/** Keeps one broken panel from blanking the whole page, and shows what broke. */
export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`[Entry Radar] ${this.props.label} crashed:`, error, info.componentStack)
  }

  componentDidUpdate(prev: Props) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    if (this.props.fallback !== undefined) return this.props.fallback
    return (
      <section className="card card-muted" role="alert">
        <h3>{this.props.label} could not be drawn</h3>
        <p className="muted">
          {this.props.detail ?? 'The analysis itself finished, but this part of the page hit an error. Please send this text so it can be fixed:'}
        </p>
        <pre style={{ whiteSpace: 'pre-wrap', fontSize: 12, margin: 0, overflowX: 'auto' }}>
          {error.name}: {error.message}
          {error.stack ? `\n\n${error.stack.split('\n').slice(1, 8).join('\n')}` : ''}
        </pre>
      </section>
    )
  }
}
