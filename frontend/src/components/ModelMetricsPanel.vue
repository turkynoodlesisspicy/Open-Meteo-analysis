<script setup>
import { computed } from 'vue'

const props = defineProps({
  metrics: {
    type: Array,
    default: () => [],
  },
  loading: {
    type: Boolean,
    default: false,
  },
})

function toNumber(value) {
  const n = Number(value)
  return Number.isFinite(n) ? n : Number.POSITIVE_INFINITY
}

function format(value) {
  const n = Number(value)
  return Number.isFinite(n) ? n.toFixed(4) : '-'
}

function modelLabel(model) {
  const mapping = {
    linear_regression: '线性回归',
    decision_tree: '决策树回归',
    moving_average: '移动平均',
  }
  return mapping[model] || model
}

const ranked = computed(() => {
  return [...props.metrics].sort((a, b) => toNumber(a.RMSE ?? a.rmse) - toNumber(b.RMSE ?? b.rmse))
})

const winner = computed(() => ranked.value[0] || null)
</script>

<template>
  <aside class="rounded-2xl border border-slate-700/60 bg-slate-900/70 p-4 backdrop-blur">
    <div class="mb-4 flex items-center justify-between">
      <h2 class="font-display text-lg font-semibold text-white">模型评估指标</h2>
      <span class="font-mono text-xs uppercase tracking-[0.18em] text-slate-400">MAE / RMSE / R²</span>
    </div>
    <div class="mb-4 rounded-lg border border-slate-700/70 bg-slate-950/50 p-2 text-xs text-slate-300">
      <p>MAE：平均绝对误差</p>
      <p>RMSE：均方根误差</p>
      <p>R²：拟合优度（越接近 1 越好）</p>
    </div>

    <div v-if="loading" class="space-y-3">
      <div class="h-16 animate-pulse rounded-xl bg-slate-800/80" />
      <div class="h-16 animate-pulse rounded-xl bg-slate-800/80" />
      <div class="h-16 animate-pulse rounded-xl bg-slate-800/80" />
    </div>

    <div v-else class="space-y-3">
      <article
        v-for="(item, index) in ranked"
        :key="item.model"
        class="rounded-xl border p-3"
        :class="index === 0 ? 'border-emerald-400/50 bg-emerald-500/10' : 'border-slate-700/70 bg-slate-800/40'"
      >
        <div class="mb-2 flex items-center justify-between">
          <p class="font-display text-sm font-semibold text-slate-100">{{ modelLabel(item.model) }}</p>
          <span class="font-mono text-xs text-slate-400">排名 #{{ index + 1 }}</span>
        </div>
        <dl class="grid grid-cols-3 gap-2 text-xs">
          <div class="rounded-lg bg-slate-950/70 px-2 py-1.5">
            <dt class="font-mono uppercase text-slate-400">MAE</dt>
            <dd class="mt-1 font-mono text-slate-100">{{ format(item.MAE ?? item.mae) }}</dd>
          </div>
          <div class="rounded-lg bg-slate-950/70 px-2 py-1.5">
            <dt class="font-mono uppercase text-slate-400">RMSE</dt>
            <dd class="mt-1 font-mono text-slate-100">{{ format(item.RMSE ?? item.rmse) }}</dd>
          </div>
          <div class="rounded-lg bg-slate-950/70 px-2 py-1.5">
            <dt class="font-mono uppercase text-slate-400">R2</dt>
            <dd class="mt-1 font-mono text-slate-100">{{ format(item.R2 ?? item.r2) }}</dd>
          </div>
        </dl>
      </article>

      <p class="rounded-xl border border-cyan-400/40 bg-cyan-500/10 px-3 py-2 text-sm text-cyan-100" v-if="winner">
        当前最优模型: <span class="font-mono">{{ modelLabel(winner.model) }}</span>
        （RMSE 最低）
      </p>
    </div>
  </aside>
</template>
