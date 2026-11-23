import { Component } from 'react';
import type { ErrorInfo, ReactElement, ReactNode } from 'react';
import { href } from '../router';
export class Boundary extends Component<{
    children: ReactNode;
    onReset?: () => void;
    fallback?: ReactElement;
}, {
    failed: boolean;
}> {
    state = { failed: false };
    static getDerivedStateFromError() {
        return { failed: true };
    }
    componentDidCatch(error: Error, info: ErrorInfo) {
        console.error('Lydarr: a view failed to render', error, info.componentStack);
    }
    render() {
        if (!this.state.failed)
            return this.props.children;
        if (this.props.fallback !== undefined)
            return this.props.fallback;
        return (<div className="empty">
        <div className="empty-glyph" aria-hidden="true">
          ♪
        </div>
        <h2 className="empty-title">This screen could not be drawn</h2>
        <p className="empty-text">
          Something in this view failed while rendering. The rest of Lydarr still works, so
          you can move to another screen from the sidebar.
        </p>
        <p className="empty-text">
          
          Drawing a screen never writes to your library. If you had just started an action,
          it may still be running — check <span className="mono">Tasks</span> and{' '}
          <span className="mono">History</span>.
        </p>
        <p className="empty-text">
          
          Reloading usually clears it. If it comes back, the technical detail is in{' '}
          <span className="mono">Logs</span> and in your browser console.
        </p>
        <div className="empty-actions">
          <button type="button" className="btn btn-primary" onClick={() => {
                this.setState({ failed: false });
                this.props.onReset?.();
            }}>
            Try again
          </button>
          <button type="button" className="btn" onClick={() => window.location.reload()}>
            Reload Lydarr
          </button>
        </div>
      </div>);
    }
}
export function ShellBoundary({ children }: {
    children: ReactNode;
}) {
    return (<Boundary fallback={<div className="shell-fallback">
          <span className="shell-fallback-name">Lydarr</span>
          
          <span className="shell-fallback-note mono">
            navigation could not be drawn · any warnings are hidden, so check{' '}
            <span className="shell-fallback-where">Messages</span> and{' '}
            <span className="shell-fallback-where">Logs</span>
          </span>
          <a className="btn" href={href('library')}>
            Library
          </a>
          
          <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
            Reload
          </button>
        </div>}>
      {children}
    </Boundary>);
}
