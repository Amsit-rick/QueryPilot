<script setup>
defineProps({
  name: { type: String, default: 'grid' },
  size: { type: Number, default: 20 },
})
const paths = {
  grid: 'M4 4h6v6H4z M14 4h6v6h-6z M4 14h6v6H4z M14 14h6v6h-6z',
  database: 'M4 6c0-4 16-4 16 0s-16 4-16 0Z M4 6v6c0 4 16 4 16 0V6 M4 12v6c0 4 16 4 16 0v-6',
  tasks: 'M8 5h12 M8 12h12 M8 19h12 M3 5h.01 M3 12h.01 M3 19h.01',
  chart: 'M4 4v16h17 M8 15v-4 M13 15V7 M18 15V4',
  check: 'm5 12 4 4L19 6',
  users: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M17 4a4 4 0 0 1 0 7 M22 21v-2a4 4 0 0 0-3-3.8',
  layers: 'm12 3 10 5-10 5L2 8l10-5Z m-9 9 9 5 9-5 M3 16l9 5 9-5',
  gateway: 'M9 3H3v6h6V3Z M21 15h-6v6h6v-6Z M6 9v9h9 M9 6h9v9',
  settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M12 2v3 M12 19v3 M2 12h3 M19 12h3 M5 5l2 2 M17 17l2 2 M5 19l2-2 M17 7l2-2',
  plug: 'M9 3v5 M15 3v5 M7 8h10v3a5 5 0 0 1-10 0V8Z M12 16v5',
  skill: 'm12 3 3 6 6 3-6 3-3 6-3-6-6-3 6-3 3-6Z',
  plus: 'M12 5v14 M5 12h14',
  menu: 'M4 6h16 M4 12h16 M4 18h16',
  close: 'm6 6 12 12 M6 18 18 6',
  chevron: 'm9 5 7 7-7 7',
  arrow: 'M12 19V5 m-6 6 6-6 6 6',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M12 2v2 M12 20v2 M2 12h2 M20 12h2 M5 5l1.5 1.5 M17.5 17.5 19 19 M5 19l1.5-1.5 M17.5 6.5 19 5',
  moon: 'M20.5 13.5A8.5 8.5 0 0 1 10.5 3a9 9 0 1 0 10 10.5Z',
  monitor: 'M3 4h18v13H3z M8 21h8 M12 17v4',
  logout: 'M9 4H4v16h5 M12 12h9 m-4-4 4 4-4 4',
  more: 'M5 12h.01 M12 12h.01 M19 12h.01',
}
</script>
<template>
  <svg class="app-icon" :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path :d="paths[name] || paths.grid" /></svg>
</template>
