import { installWebApi } from './web-transport'

// Imported first by main.tsx: in a browser there is no Electron preload, so the
// HTTP bridge must exist before any page module touches window.transcendence.
export const isWebRuntime = typeof window !== 'undefined' && !window.transcendence
if (isWebRuntime) installWebApi()
