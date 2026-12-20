import { createApp } from 'vue'
import App from './App.vue'
import './style.css'
import './responsive.css'
createApp(App).mount('#app')

if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('./art-cache.js').catch(() => {
      // The site also works with the browser's default HTTP cache.
    })
  })
}
