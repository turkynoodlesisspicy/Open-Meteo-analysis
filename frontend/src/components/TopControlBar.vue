<script setup>
import { computed } from 'vue'

const props = defineProps({
  cities: {
    type: Array,
    default: () => [],
  },
  selectedCity: {
    type: String,
    default: '',
  },
  forecastDays: {
    type: Number,
    default: 7,
  },
  loading: {
    type: Boolean,
    default: false,
  },
  bestModel: {
    type: String,
    default: 'N/A',
  },
  bestModelKey: {
    type: String,
    default: '',
  },
  dataRange: {
    type: Object,
    default: () => ({ start: '-', end: '-' }),
  },
  thesisMode: {
    type: Boolean,
    default: false,
  },
})

const emit = defineEmits(['update:city', 'update:forecastDays', 'refresh'])

const modelBadgeClass = computed(() => {
  const modelKey = props.bestModelKey || props.bestModel
  if (modelKey === 'decision_tree') return 'bg-emerald-500/20 text-emerald-200 ring-emerald-400/40'
  if (modelKey === 'linear_regression') return 'bg-sky-500/20 text-sky-200 ring-sky-400/40'
  if (modelKey === 'moving_average') return 'bg-amber-500/20 text-amber-200 ring-amber-400/40'
  return 'bg-slate-700/40 text-slate-200 ring-slate-400/30'
})

function onCityChange(event) {
  emit('update:city', event.target.value)
}

function onForecastChange(event) {
  const value = Number(event.target.value)
  if (!Number.isFinite(value)) return
  emit('update:forecastDays', Math.min(30, Math.max(1, value)))
}
</script>

<template>
  <header class="rounded-2xl border border-cyan-300/20 bg-slate-900/75 p-5 shadow-glow backdrop-blur">
    <div class="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
      <div class="space-y-1">
        <p class="font-mono text-xs uppercase tracking-[0.24em] text-cyan-200/80">空气质量可视化平台</p>
        <h1 class="font-display text-2xl font-semibold text-white sm:text-3xl">城市空气质量预报大屏</h1>
        <p class="text-sm text-slate-300">
          历史时间范围: <span class="font-mono text-slate-100">{{ dataRange.start }}</span>
          <span class="mx-2 text-slate-500">至</span>
          <span class="font-mono text-slate-100">{{ dataRange.end }}</span>
        </p>
      </div>

      <div
        class="grid w-full grid-cols-1 gap-3 sm:grid-cols-2 lg:w-auto"
        :class="thesisMode ? 'lg:grid-cols-[auto]' : 'lg:grid-cols-[180px_140px_auto_auto]'"
      >
        <template v-if="!thesisMode">
        <label class="flex flex-col gap-1">
          <span class="text-xs font-semibold uppercase tracking-[0.2em] text-slate-300">城市</span>
          <select
            :value="selectedCity"
            :disabled="loading"
            class="rounded-xl border border-slate-700 bg-slate-950/85 px-3 py-2 text-sm text-slate-100 outline-none transition focus:border-cyan-400"
            @change="onCityChange"
          >
            <option v-for="city in cities" :key="city" :value="city">{{ city }}</option>
          </select>
        </label>

        <label class="flex flex-col gap-1">
          <span class="text-xs font-semibold uppercase tracking-[0.2em] text-slate-300">预测天数</span>
          <input
            type="number"
            min="1"
            max="30"
            :value="forecastDays"
            :disabled="loading"
            class="rounded-xl border border-slate-700 bg-slate-950/85 px-3 py-2 text-sm text-slate-100 outline-none transition focus:border-cyan-400"
            @change="onForecastChange"
          />
        </label>
        </template>

        <div class="flex items-end">
          <span
            class="inline-flex h-10 items-center rounded-xl px-3 text-xs font-semibold uppercase tracking-[0.12em] ring-1"
            :class="modelBadgeClass"
          >
            RMSE 最优模型: {{ bestModel }}
          </span>
        </div>

        <div v-if="!thesisMode" class="flex items-end justify-start lg:justify-end">
          <button
            type="button"
            :disabled="loading"
            class="h-10 rounded-xl border border-cyan-400/50 bg-cyan-500/15 px-4 text-sm font-semibold text-cyan-200 transition hover:bg-cyan-500/25 disabled:cursor-not-allowed disabled:opacity-60"
            @click="emit('refresh')"
          >
            {{ loading ? '刷新中...' : '刷新数据' }}
          </button>
        </div>
      </div>
    </div>
  </header>
</template>
