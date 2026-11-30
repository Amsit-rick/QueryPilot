<script setup>
import { computed, nextTick, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import AppearanceToggle from './AppearanceToggle.vue'

const props = defineProps({
  view: { type: String, required: true },
  profile: { type: Object, default: null },
  datasourcesCount: { type: Number, default: 0 },
  tasks: { type: Array, default: () => [] },
  appearance: { type: String, default: 'system' },
  appearanceLabel: { type: String, default: '跟随系统' },
})
const emit = defineEmits(['navigate', 'resume-task', 'new-query', 'logout', 'change-appearance'])
const isAdmin = computed(() => props.profile?.roles?.includes('admin'))
const username = computed(() => props.profile?.username || props.profile?.subject || '当前账号')
const roleLabel = computed(() => props.profile?.role || (props.profile?.roles || []).join(' / ') || '用户')
const mobileOpen = ref(false)
const menuButton = ref(null)
const navigation = computed(() => [
  { view: 'datasources', title: '数据源', icon: 'database', count: props.datasourcesCount, admin: true },
  { view: 'tasks', title: '数据任务', icon: 'tasks', count: props.tasks.length },
  { view: 'proactive', title: '主动分析', icon: 'chart' },
  { view: 'approvals', title: '审批中心', icon: 'check', admin: true },
  { view: 'users', title: '用户管理', icon: 'users', admin: true },
  { view: 'semantics', title: '语义层', icon: 'layers', admin: true },
  { view: 'gateways', title: '数据网关', icon: 'gateway', admin: true },
  { view: 'models', title: '模型运营', icon: 'settings', admin: true },
  { view: 'mcp', title: 'MCP 集成', icon: 'plug', admin: true },
  { view: 'skills', title: 'Skill 发布', icon: 'skill', admin: true },
].filter(item => !item.admin || isAdmin.value))
async function closeMenu(restoreFocus = false) {
  if (!mobileOpen.value) return
  mobileOpen.value = false
  if (restoreFocus) {
    await nextTick()
    menuButton.value?.focus()
  }
}
function navigate(view) { closeMenu(true); emit('navigate', view) }
function newQuery() { closeMenu(true); emit('new-query') }
function resume(id) { closeMenu(true); emit('resume-task', id) }
</script>
<template>
  <aside class="workspace-sidebar" :class="{ 'navigation-open': mobileOpen }" @keydown.esc.stop="closeMenu(true)">
    <div class="brand">
      <span class="mark">Q</span><div><strong>Query Pilot</strong><small>数据查询工作台</small></div>
      <button ref="menuButton" type="button" class="nav-toggle" :aria-label="mobileOpen ? '关闭导航' : '打开导航'" :aria-expanded="mobileOpen" aria-controls="workspace-navigation" @click="mobileOpen = !mobileOpen"><AppIcon :name="mobileOpen ? 'close' : 'menu'" /></button>
    </div>
    <div id="workspace-navigation" class="sidebar-body">
      <div class="sidebar-scroll">
        <button class="new" aria-label="＋ 新建任务" @click="newQuery"><AppIcon name="plus" :size="18" /><span>新建任务</span></button>
        <nav class="workspace-nav" aria-label="工作区导航">
          <div class="nav-label">工作区资源</div>
          <button v-for="item in navigation" :key="item.view" :class="{ active: view === item.view || (item.view === 'tasks' && view === 'task') }" :aria-current="view === item.view || (item.view === 'tasks' && view === 'task') ? 'page' : undefined" @click="navigate(item.view)">
            <AppIcon :name="item.icon" :size="19" /><span class="nav-item-label">{{ item.title }}</span><small v-if="item.count !== undefined">{{ item.count }}</small>
          </button>
        </nav>
        <div class="side-title">最近任务</div>
        <button v-for="item in tasks.slice(0, 8)" :key="item.id" class="history task-link" @click="resume(item.id)"><AppIcon name="tasks" :size="16" /><span class="history-q">{{ item.title || item.question }}</span><span class="task-dot" :class="item.status"></span></button>
      </div>
      <div class="sidebar-appearance"><AppearanceToggle :mode="appearance" :label="appearanceLabel" @change="emit('change-appearance')" /></div>
      <div class="side-footer">
        <div class="account-avatar">{{ username.slice(0, 1).toUpperCase() }}</div>
        <button class="account-summary" aria-label="个人资料" @click="navigate('profile')"><b>{{ username }}</b><small>{{ roleLabel }} · {{ profile?.tenant_id || 'default' }}</small></button>
        <button class="account-more" aria-label="会话管理" title="会话管理" @click="navigate('sessions')"><AppIcon name="more" :size="18" /></button>
        <button class="account-exit" aria-label="退出账号" title="退出账号" @click="emit('logout')"><AppIcon name="logout" :size="17" /></button>
      </div>
    </div>
  </aside>
</template>
