import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './App'
import { useApp } from './store'
import './styles.css'

const root = document.getElementById('root')
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}

// Development aid: the store is reachable from the console (and the smoke
// test) as `__aicaption.store`.  It is not exposed in production builds.
if (import.meta.env.DEV || import.meta.env.SSR) {
  ;(window as unknown as { __aicaption?: unknown }).__aicaption = { store: useApp }
}
