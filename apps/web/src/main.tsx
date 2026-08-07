import React from 'react';
import ReactDOM from 'react-dom/client';
// Self-hosted Inter, bundled by Vite. Not the Google Fonts CDN: this app is
// government-facing, a third-party request on every page load is a privacy
// and availability dependency we don't need, and some county networks block
// those domains. Variable weight covers 400/500/600/700 in one file.
import '@fontsource-variable/inter';

import { AppRouter } from './router/AppRouter';
import { initThemeListener } from './state/themeStore';
import 'leaflet/dist/leaflet.css';
import 'leaflet.markercluster/dist/MarkerCluster.css';
import 'leaflet.markercluster/dist/MarkerCluster.Default.css';
import './styles/globals.css';

// The `dark` class is already on <html> by now - index.html sets it inline
// before first paint. This only registers the OS-change listener, so a
// 'system' preference keeps tracking after load.
initThemeListener();

ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    <AppRouter />
  </React.StrictMode>,
);
