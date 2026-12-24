import { createApp } from 'vue'
import 'element-plus/theme-chalk/dark/css-vars.css'
import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import 'element-plus/es/components/notification/style/css'
import 'element-plus/es/components/loading/style/css'
import App from './App.vue'
import LoadError from './components/LoadError.vue'
import RecentSearchInput from './components/RecentSearchInput.vue'
import router from './router'
import { applyTheme, appState } from './store'
import './styles.css'

applyTheme(appState.theme)

const app = createApp(App)
app.component('RecentSearchInput', RecentSearchInput)
app.component('LoadError', LoadError)
app.use(router)
app.mount('#app')
