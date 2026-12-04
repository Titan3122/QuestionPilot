import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App.jsx';
import { loadConfig } from './auth.js';
import './styles.css';

loadConfig()
  .then(() => createRoot(document.getElementById('root')).render(<StrictMode><BrowserRouter><App /></BrowserRouter></StrictMode>))
  .catch(() => { document.getElementById('root').textContent = 'The application is not configured (config.json missing).'; });
