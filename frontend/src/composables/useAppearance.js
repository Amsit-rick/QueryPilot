import { onUnmounted, ref } from 'vue'
import { createAppearanceController } from '../lib/appearance.mjs'

export function useAppearance() {
  const appearance = ref('system')
  const appearanceLabel = ref('跟随系统')
  const controller = createAppearanceController({
    onChange(state) {
      appearance.value = state.preference
      appearanceLabel.value = state.label
    },
  })
  controller.start()
  onUnmounted(() => controller.stop())
  return { appearance, appearanceLabel, cycleAppearance: controller.cycle }
}
