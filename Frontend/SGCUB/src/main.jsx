import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import ThemeProvider from './theme/ThemeProvider'
import './index.css'
import App from './App.jsx'

const RELOADED_AFTER_DEPLOY = 'reloadedAfterDeploy'

window.addEventListener('vite:preloadError', (event) => {
  if (sessionStorage.getItem(RELOADED_AFTER_DEPLOY)) return
  event.preventDefault()
  sessionStorage.setItem(RELOADED_AFTER_DEPLOY, '1')
  window.location.reload()
})

window.addEventListener('load', () => sessionStorage.removeItem(RELOADED_AFTER_DEPLOY))

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </StrictMode>,
)
