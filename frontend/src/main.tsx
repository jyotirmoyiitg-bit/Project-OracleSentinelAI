import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import './styles.css'
import './looks.css'
import { applyLook, effectiveLook, rememberedDefault, storedLook } from './look'

// Phase 33: draw the first frame in the right look, before the session answers.
applyLook(effectiveLook(storedLook(), rememberedDefault()))

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
