import './web-node';
import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import './index.css';

class HoleErrorBoundary extends React.Component<{ children: React.ReactNode }, { error: Error | null }> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error('HoleA.I render crash:', error, info);
  }

  render() {
    if (this.state.error) {
      return (
        <div style={{ minHeight: '100vh', background: '#02030a', color: '#e5e7eb', padding: 32, fontFamily: 'ui-sans-serif, system-ui' }}>
          <div style={{ maxWidth: 900, margin: '0 auto', border: '1px solid #7f1d1d', background: '#09090b', borderRadius: 18, padding: 24 }}>
            <h1 style={{ color: '#f87171', fontSize: 22, marginBottom: 12 }}>HoleA.I crashed while loading</h1>
            <p style={{ color: '#a1a1aa', fontSize: 14, marginBottom: 16 }}>This fallback prevents the black-screen bug and shows the actual error.</p>
            <pre style={{ whiteSpace: 'pre-wrap', background: '#18181b', color: '#fecaca', padding: 16, borderRadius: 12, fontSize: 12 }}>{String(this.state.error?.stack || this.state.error?.message || this.state.error)}</pre>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <HoleErrorBoundary>
      <App />
    </HoleErrorBoundary>
  </React.StrictMode>,
);
