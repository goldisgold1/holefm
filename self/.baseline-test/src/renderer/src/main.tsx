import { isWebRuntime } from './platform/install-web'
import React from 'react'
import ReactDOM from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { HashRouter } from 'react-router-dom'
import App from './App'
import { ServerGate } from './platform/ServerSession'
import { installAppearance } from './store'
import './holeai.css'
import './styles.css'
import './premium.css'
import './rize-theme.css'
import './time-tracking.css'
import './accounting.css'
import './sleep.css'

installAppearance()

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 10_000, refetchOnWindowFocus: isWebRuntime },
    mutations: { retry: 0 }
  }
})

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <HashRouter>
        {isWebRuntime ? <ServerGate><App /></ServerGate> : <App />}
      </HashRouter>
    </QueryClientProvider>
  </React.StrictMode>
)

if (isWebRuntime && 'serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => { void navigator.serviceWorker.register('/sw.js').catch(() => undefined) })
}
