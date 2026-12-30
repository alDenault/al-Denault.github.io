// Two ways to open the same app:
//   /       showcase site for the laptop: phone frame, presenter panel, "Viewing as" role switcher
//   /app/   the MenoEase phone app: full screen, installable to the home screen, sign in as one person
export const APP_MODE = window.location.pathname.startsWith('/app')

export function setupInstallableApp() {
  const add = (tag, attrs) => { const el = document.createElement(tag); Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v)); document.head.appendChild(el) }
  add('link', { rel: 'manifest', href: '/manifest.webmanifest' })
  add('link', { rel: 'apple-touch-icon', href: '/icons/apple-touch-icon.png' })
  add('meta', { name: 'apple-mobile-web-app-capable', content: 'yes' })
  add('meta', { name: 'mobile-web-app-capable', content: 'yes' })
  add('meta', { name: 'apple-mobile-web-app-title', content: 'MenoEase' })
  add('meta', { name: 'apple-mobile-web-app-status-bar-style', content: 'default' })
  document.title = 'MenoEase'
  if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost')) {
    navigator.serviceWorker.register('/app/sw.js', { scope: '/app/' }).catch(() => {})
  }
}
