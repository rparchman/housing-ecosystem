import React from 'react';

interface Props {
  children: React.ReactNode;
}

interface State {
  error: Error | null;
}

/**
 * Catches render-time errors anywhere below it in the tree and shows a
 * friendly fallback instead of an unstyled blank page. We hit exactly this
 * failure mode once already (an unguarded `.toLocaleString()` call on a
 * null assessed_value crashed the whole app with no visible error), and
 * with real, messier land-bank data now flowing in there's a good chance
 * some other nullable field trips a similar bug eventually. This doesn't
 * fix bugs — it just keeps one bad render from taking down the entire app.
 */
export class ErrorBoundary extends React.Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    // eslint-disable-next-line no-console
    console.error('Unhandled render error:', error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="p-8 max-w-lg mx-auto text-center">
          <h1 className="text-xl font-bold mb-2">Something went wrong</h1>
          <p className="text-ink-muted mb-4">
            This page hit an unexpected error. Reloading usually fixes it.
          </p>
          <button
            onClick={() => window.location.reload()}
            className="px-4 py-2 bg-brand-500 text-white rounded-lg hover:bg-brand-600 transition-colors duration-150"
          >
            Reload page
          </button>
        </div>
      );
    }

    return this.props.children;
  }
}
