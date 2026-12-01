// main.jsx — Vite entry point.
// Mounts the KampongWatch app and pulls in global styles.
import React from 'react';
import { createRoot } from 'react-dom/client';
import './styles.css';
import App from './app.jsx';

createRoot(document.getElementById('root')).render(<App />);
