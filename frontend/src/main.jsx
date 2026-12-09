import React from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { App } from './App'
import { SessionProvider } from './context/Session'
import './styles.css'

createRoot(document.getElementById('root')).render(
  <BrowserRouter><SessionProvider><App /></SessionProvider></BrowserRouter>,
)
