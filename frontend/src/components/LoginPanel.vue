<script setup>
import AppearanceToggle from './AppearanceToggle.vue'
defineProps({
  username: { type: String, default: '' },
  password: { type: String, default: '' },
  error: { type: String, default: '' },
  loading: { type: Boolean, default: false },
  appearance: { type: String, default: 'system' },
  appearanceLabel: { type: String, default: '跟随系统' },
})
defineEmits(['submit', 'update:username', 'update:password', 'change-appearance'])
</script>
<template>
  <div class="login">
    <div class="login-tools"><AppearanceToggle :mode="appearance" :label="appearanceLabel" @change="$emit('change-appearance')" /></div>
    <form @submit.prevent="$emit('submit')">
      <div class="login-mark" aria-hidden="true">Q</div>
      <h1>Query Pilot</h1><p>登录数据查询工作台</p>
      <label class="login-field" for="login-username">用户名<input id="login-username" :value="username" @input="$emit('update:username', $event.target.value)" autocomplete="username" placeholder="用户名" :aria-invalid="Boolean(error)" :aria-describedby="error ? 'login-error' : undefined"></label>
      <label class="login-field" for="login-password">密码<input id="login-password" :value="password" @input="$emit('update:password', $event.target.value)" type="password" autocomplete="current-password" placeholder="密码" :aria-invalid="Boolean(error)" :aria-describedby="error ? 'login-error' : undefined"></label>
      <button class="run" type="submit" :disabled="loading">{{ loading ? '登录中…' : '登录' }}</button>
      <div v-if="error" id="login-error" class="error" role="alert">{{ error }}</div>
      <div class="login-footer">账号和权限由所连接的 QueryPilot 服务管理。</div>
    </form>
  </div>
</template>
