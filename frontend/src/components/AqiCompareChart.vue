<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  city: {
    type: String,
    default: '',
  },
  historyData: {
    type: Array,
    default: () => [],
  },
  predictions: {
    type: Object,
    default: () => ({
      linear_regression: [],
      decision_tree: [],
      moving_average: [],
    }),
  },
  loading: {
    type: Boolean,
    default: false,
  },
  thesisMode: {
    type: Boolean,
    default: false,
  },
})

const chartRef = ref(null)
let chart = null

function createDateMap(rows) {
  const map = new Map()
  rows.forEach((item) => {
    const key = item.date
    const value = Number(item.AQI)
    if (!key || Number.isNaN(value)) return
    map.set(key, value)
  })
  return map
}

const historyMap = computed(() => createDateMap(props.historyData))

const axisDates = computed(() => {
  const dateSet = new Set(props.historyData.map((row) => row.date))
  Object.values(props.predictions || {}).forEach((rows) => {
    ;(rows || []).forEach((row) => dateSet.add(row.date))
  })
  return Array.from(dateSet).sort()
})

const forecastStartDate = computed(() => {
  const dates = []
  Object.values(props.predictions || {}).forEach((rows) => {
    if (rows && rows.length) {
      dates.push(rows[0].date)
    }
  })
  return dates.sort()[0] || null
})

function buildHistoricalSeries() {
  return axisDates.value.map((date) => {
    const value = historyMap.value.get(date)
    return value === undefined ? null : Number(value.toFixed(4))
  })
}

function buildForecastSeries(modelKey) {
  const rows = props.predictions?.[modelKey] || []
  const map = createDateMap(rows)
  const values = axisDates.value.map((date) => (map.has(date) ? Number(map.get(date).toFixed(4)) : null))

  if (props.historyData.length && rows.length) {
    const lastHistory = props.historyData[props.historyData.length - 1]
    const idx = axisDates.value.indexOf(lastHistory.date)
    if (idx >= 0) {
      values[idx] = Number(lastHistory.AQI)
    }
  }

  return values
}

function buildOption() {
  const historical = buildHistoricalSeries()
  const isThesis = props.thesisMode

  return {
    backgroundColor: isThesis ? '#0b1220' : 'transparent',
    animationDuration: 650,
    animationEasing: 'cubicOut',
    tooltip: {
      trigger: 'axis',
      backgroundColor: isThesis ? 'rgba(6, 11, 24, 0.96)' : 'rgba(2, 6, 23, 0.92)',
      borderColor: 'rgba(148, 163, 184, 0.35)',
      textStyle: { color: '#e2e8f0', fontSize: isThesis ? 14 : 12 },
    },
    legend: {
      top: 4,
      textStyle: {
        color: '#cbd5e1',
        fontFamily: 'Noto Sans SC',
        fontSize: isThesis ? 16 : 12,
      },
      itemGap: 16,
    },
    grid: {
      left: 48,
      right: 22,
      top: 56,
      bottom: 64,
    },
    dataZoom: isThesis
      ? [
          {
            type: 'inside',
            start: 60,
            end: 100,
          },
        ]
      : [
          {
            type: 'inside',
            start: 60,
            end: 100,
          },
          {
            type: 'slider',
            height: 18,
            bottom: 16,
            borderColor: 'rgba(148, 163, 184, 0.2)',
            backgroundColor: 'rgba(15, 23, 42, 0.45)',
            fillerColor: 'rgba(34, 211, 238, 0.25)',
          },
        ],
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: axisDates.value,
      axisLine: { lineStyle: { color: 'rgba(148, 163, 184, 0.28)' } },
      axisLabel: {
        color: '#94a3b8',
        fontFamily: 'Noto Sans SC',
        fontSize: isThesis ? 13 : 12,
      },
    },
    yAxis: {
      type: 'value',
      name: 'AQI 值',
      nameTextStyle: {
        color: '#e2e8f0',
        fontFamily: 'Noto Sans SC',
        fontSize: isThesis ? 13 : 12,
      },
      splitLine: { lineStyle: { color: 'rgba(148, 163, 184, 0.12)' } },
      axisLabel: {
        color: '#cbd5e1',
        fontFamily: 'JetBrains Mono',
        fontSize: isThesis ? 13 : 12,
      },
    },
    series: [
      {
        name: '历史 AQI（真实值）',
        type: 'line',
        data: historical,
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 3, color: '#14b8a6' },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: 'rgba(20, 184, 166, 0.25)' },
            { offset: 1, color: 'rgba(20, 184, 166, 0.02)' },
          ]),
        },
        markLine: forecastStartDate.value
          ? {
              symbol: ['none', 'none'],
              lineStyle: { type: 'dashed', color: '#f59e0b' },
              label: {
                color: '#fbbf24',
                formatter: '预测起点',
              },
              data: [{ xAxis: forecastStartDate.value }],
            }
          : undefined,
      },
      {
        name: '线性回归预测值',
        type: 'line',
        data: buildForecastSeries('linear_regression'),
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 2, type: 'dashed', color: '#38bdf8' },
      },
      {
        name: '决策树预测值',
        type: 'line',
        data: buildForecastSeries('decision_tree'),
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 2, type: 'dashed', color: '#34d399' },
      },
      {
        name: '移动平均预测值',
        type: 'line',
        data: buildForecastSeries('moving_average'),
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 2, type: 'dashed', color: '#f59e0b' },
      },
    ],
  }
}

function ensureChart() {
  if (!chartRef.value) return
  if (!chart) {
    chart = echarts.init(chartRef.value)
  }
}

function renderChart() {
  ensureChart()
  if (!chart) return
  chart.setOption(buildOption(), true)
}

function handleResize() {
  if (chart) chart.resize()
}

watch(
  () => [props.historyData, props.predictions],
  async () => {
    await nextTick()
    renderChart()
  },
  { deep: true },
)

onMounted(async () => {
  await nextTick()
  renderChart()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (chart) {
    chart.dispose()
    chart = null
  }
})
</script>

<template>
  <section class="rounded-2xl border border-slate-700/60 bg-slate-900/70 p-4 backdrop-blur">
    <div class="mb-4 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h2 class="font-display text-xl font-semibold text-white">AQI 趋势与模型预测对比</h2>
        <p class="text-sm text-slate-300">
          城市：<span class="font-mono text-slate-100">{{ city || '-' }}</span>
        </p>
      </div>
      <p class="font-mono text-xs tracking-[0.05em] text-slate-400">历史真实值 + 未来预测值（同图对比）</p>
    </div>

    <div
      class="relative h-[420px] w-full overflow-hidden rounded-xl border border-slate-700/70"
      :class="thesisMode ? 'bg-[#0b1220]' : 'bg-slate-950/65'"
    >
      <div ref="chartRef" class="h-full w-full" />
      <div
        v-if="loading"
        class="absolute inset-0 flex items-center justify-center bg-slate-950/60 text-sm font-semibold text-cyan-100"
      >
        图表数据加载中...
      </div>
    </div>
  </section>
</template>
