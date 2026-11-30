<script setup>
import AppIcon from './AppIcon.vue'
defineProps({
  mode: { type: String, default: 'system' },
  label: { type: String, default: '跟随系统' },
})
defineEmits(['change'])
</script>
<template>
  <button type="button" class="appearance-toggle" :aria-label="'外观：' + label + '，点击切换'" :title="'外观：' + label" @click="$emit('change')">
    <AppIcon :name="mode === 'system' ? 'monitor' : mode === 'dark' ? 'moon' : 'sun'" :size="17" /><span>{{ label }}</span>
  </button>
</template>
