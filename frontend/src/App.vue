<script setup>
import { computed, onMounted, ref } from 'vue'
import AqiCompareChart from './components/AqiCompareChart.vue'
import ModelMetricsPanel from './components/ModelMetricsPanel.vue'
import TopControlBar from './components/TopControlBar.vue'
import { API_BASE_URL, getHistory, getMetrics, getPredict } from './composables/useAirQualityApi'

const MODEL_KEYS = ['linear_regression', 'decision_tree', 'moving_average']
const MODEL_NAME_MAP = {
  linear_regression: '线性回归',
  decision_tree: '决策树回归',
  moving_average: '移动平均',
}

const cityOptions = ref([])
const selectedCity = ref('')
const forecastDays = ref(7)
const thesisMode = ref(false)

const historyRows = ref([])
const metricsRows = ref([])
const predictions = ref({
  linear_regression: [],
  decision_tree: [],
  moving_average: [],
})

const loading = ref(false)
const initialized = ref(false)
const errorMessage = ref('')
const requestId = ref(0)

const rankedMetrics = computed(() => {
  return [...metricsRows.value].sort((a, b) => Number(a.RMSE ?? a.rmse) - Number(b.RMSE ?? b.rmse))
})

const bestModel = computed(() => rankedMetrics.value[0]?.model || 'N/A')
const bestModelLabel = computed(() => MODEL_NAME_MAP[bestModel.value] || bestModel.value)

const dataRange = computed(() => {
  if (!historyRows.value.length) {
    return { start: '-', end: '-' }
  }
  return {
    start: historyRows.value[0].date,
    end: historyRows.value[historyRows.value.length - 1].date,
  }
})

const previewRows = computed(() => {
  const payload = { history: [], forecast: [] }
  if (!historyRows.value.length) return payload

  payload.history = historyRows.value.slice(-7)
  const forecastMap = new Map()

  MODEL_KEYS.forEach((modelKey) => {
    ;(predictions.value[modelKey] || []).forEach((row) => {
      if (!forecastMap.has(row.date)) {
        forecastMap.set(row.date, {
          date: row.date,
          linear_regression: null,
          decision_tree: null,
          moving_average: null,
        })
      }
      forecastMap.get(row.date)[modelKey] = Number(row.AQI)
    })
  })

  payload.forecast = Array.from(forecastMap.values()).sort((a, b) => a.date.localeCompare(b.date))
  return payload
})

function normalizeRows(rows) {
  return (rows || []).map((row) => ({
    ...row,
    AQI: Number(row.AQI),
    'PM2.5': Number(row['PM2.5']),
    PM10: Number(row.PM10),
  }))
}

async function loadCityOptions() {
  const response = await getHistory({ limit: 20000 })
  const cities = [...new Set((response?.data || []).map((item) => item.city))]
    .filter(Boolean)
    .sort((a, b) => String(a).localeCompare(String(b)))

  cityOptions.value = cities
  if (!selectedCity.value && cities.length) {
    selectedCity.value = cities[0]
  }
}

async function loadDashboardData() {
  if (!selectedCity.value) return

  const current = ++requestId.value
  loading.value = true
  errorMessage.value = ''

  try {
    const [historyRes, metricsRes, linearRes, treeRes, maRes] = await Promise.all([
      getHistory({ city: selectedCity.value, limit: 20000 }),
      getMetrics(),
      getPredict({ city: selectedCity.value, days: forecastDays.value, model: 'linear_regression' }),
      getPredict({ city: selectedCity.value, days: forecastDays.value, model: 'decision_tree' }),
      getPredict({ city: selectedCity.value, days: forecastDays.value, model: 'moving_average' }),
    ])

    if (current !== requestId.value) return

    historyRows.value = normalizeRows(historyRes?.data || [])
    metricsRows.value = metricsRes?.models || []
    predictions.value = {
      linear_regression: normalizeRows(linearRes?.predictions || []),
      decision_tree: normalizeRows(treeRes?.predictions || []),
      moving_average: normalizeRows(maRes?.predictions || []),
    }
  } catch (error) {
    if (current !== requestId.value) return
    errorMessage.value = error instanceof Error ? error.message : '请求失败，请检查后端服务'
  } finally {
    if (current === requestId.value) {
      loading.value = false
    }
  }
}

async function initializeDashboard() {
  loading.value = true
  try {
    await loadCityOptions()
    await loadDashboardData()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '初始化失败，请检查接口'
  } finally {
    initialized.value = true
    loading.value = false
  }
}

function handleCityUpdate(city) {
  selectedCity.value = city
  loadDashboardData()
}

function handleForecastDaysUpdate(days) {
  forecastDays.value = days
  loadDashboardData()
}

function toggleThesisMode() {
  thesisMode.value = !thesisMode.value
}

onMounted(() => {
  initializeDashboard()
})
</script>

<template>
  <button
    type="button"
    class="fixed right-3 top-3 z-50 rounded-full border border-slate-500/40 bg-slate-900/55 px-3 py-1.5 text-[11px] text-slate-300 opacity-70 transition hover:opacity-100"
    @click="toggleThesisMode"
  >
    {{ thesisMode ? '退出论文模式' : '论文模式' }}
  </button>

  <main class="relative min-h-screen px-4 py-6 text-slate-100 sm:px-6 lg:px-10">
    <div
      v-if="!thesisMode"
      class="pointer-events-none absolute inset-0 opacity-50"
      style="background-image: linear-gradient(rgba(148,163,184,0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,0.06) 1px, transparent 1px); background-size: 28px 28px"
    />

    <div class="relative mx-auto flex w-full max-w-[1400px] flex-col gap-5">
      <TopControlBar
        :cities="cityOptions"
        :selected-city="selectedCity"
        :forecast-days="forecastDays"
        :loading="loading"
        :best-model="bestModelLabel"
        :best-model-key="bestModel"
        :data-range="dataRange"
        :thesis-mode="thesisMode"
        @update:city="handleCityUpdate"
        @update:forecastDays="handleForecastDaysUpdate"
        @refresh="loadDashboardData"
      />

      <div class="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <AqiCompareChart
          :city="selectedCity"
          :history-data="historyRows"
          :predictions="predictions"
          :loading="loading"
          :thesis-mode="thesisMode"
        />
        <ModelMetricsPanel :metrics="metricsRows" :loading="loading" />
      </div>

      <section class="rounded-2xl border border-slate-700/60 bg-slate-900/70 p-4 backdrop-blur">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 class="font-display text-lg font-semibold text-white">数据快照</h3>
          <p v-if="!thesisMode" class="font-mono text-xs uppercase tracking-[0.14em] text-slate-400">API 地址：{{ API_BASE_URL }}</p>
        </div>

        <div v-if="errorMessage" class="mb-4 rounded-xl border border-red-400/40 bg-red-500/10 px-3 py-2 text-sm text-red-100">
          {{ errorMessage }}
        </div>

        <div v-if="initialized" class="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div class="overflow-x-auto rounded-xl border border-slate-700/70">
            <table class="min-w-full text-left text-sm">
              <thead class="bg-slate-950/70 text-xs uppercase tracking-[0.12em] text-slate-400">
                <tr>
                  <th class="px-3 py-2">最近日期</th>
                  <th class="px-3 py-2">AQI</th>
                  <th class="px-3 py-2">PM2.5</th>
                  <th class="px-3 py-2">PM10</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in previewRows.history" :key="`h-${row.date}`" class="border-t border-slate-800/80">
                  <td class="px-3 py-2 font-mono text-slate-300">{{ row.date }}</td>
                  <td class="px-3 py-2 font-mono text-slate-100">{{ Number(row.AQI).toFixed(2) }}</td>
                  <td class="px-3 py-2 font-mono text-slate-100">{{ Number(row['PM2.5']).toFixed(2) }}</td>
                  <td class="px-3 py-2 font-mono text-slate-100">{{ Number(row.PM10).toFixed(2) }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="overflow-x-auto rounded-xl border border-slate-700/70">
            <table class="min-w-full text-left text-sm">
              <thead class="bg-slate-950/70 text-xs uppercase tracking-[0.12em] text-slate-400">
                <tr>
                  <th class="px-3 py-2">预测日期</th>
                  <th class="px-3 py-2">决策树预测</th>
                  <th class="px-3 py-2">线性回归预测</th>
                  <th class="px-3 py-2">移动平均预测</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in previewRows.forecast" :key="`f-${row.date}`" class="border-t border-slate-800/80">
                  <td class="px-3 py-2 font-mono text-slate-300">{{ row.date }}</td>
                  <td class="px-3 py-2 font-mono text-emerald-200">{{ row.decision_tree?.toFixed?.(2) || '-' }}</td>
                  <td class="px-3 py-2 font-mono text-sky-200">{{ row.linear_regression?.toFixed?.(2) || '-' }}</td>
                  <td class="px-3 py-2 font-mono text-amber-200">{{ row.moving_average?.toFixed?.(2) || '-' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  </main>
</template>
