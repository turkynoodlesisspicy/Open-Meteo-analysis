# 空气质量预报大屏系统（Atmosphere Forecast）

## 1. 项目简介
本项目是一个基于机器学习的空气质量预测前后端分离 Web 大屏系统：后端通过 Python + FastAPI 提供空气质量历史数据、模型评估结果与未来趋势预测接口，前端使用 Vue 3 构建可视化大屏，结合 ECharts 展示 AQI、PM2.5、PM10 的历史变化与多模型预测对比，支持快速观察污染变化趋势与模型效果。

## 2. 核心技术栈
- Python
- FastAPI
- Scikit-learn
- Pandas
- Uvicorn
- Vue 3
- TailwindCSS
- ECharts
- Vite

## 3. 项目结构
```text
atmosphereforcast/
├─ app.py                          # FastAPI 后端入口（API 服务）
├─ data_fetcher.py                 # 空气质量历史数据抓取与清洗
├─ train_linear_regression.py      # 模型训练与对比（线性回归/决策树/移动平均）
├─ air_quality_daily.csv           # 训练与接口使用的日级空气质量数据
├─ model_outputs/                  # 模型产物与评估输出
├─ model_compare_outputs/          # 模型对比结果输出
├─ .venv/                          # Python 虚拟环境
└─ frontend/                       # 前端工程（Vue 3 + Vite + Tailwind + ECharts）
   ├─ src/
   ├─ public/
   ├─ package.json
   └─ .env.example
```

## 4. 启动指南（重点）
以下以 Windows PowerShell 为例。

### 4.1 启动后端（FastAPI）
1. 进入项目根目录：
```powershell
cd D:\atmosphereforcast
```

2. 激活 `.venv` 虚拟环境：
```powershell
.\.venv\Scripts\Activate.ps1
```

3. 如果首次启动或依赖缺失，安装后端依赖：
```powershell
pip install fastapi uvicorn pandas scikit-learn joblib requests
```

4. 启动 FastAPI 服务：
```powershell
uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

5. 启动后可访问：
- API 根地址: [http://127.0.0.1:8000](http://127.0.0.1:8000)
- 接口文档: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

> 若 PowerShell 提示脚本执行受限，可临时执行：
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```
然后重新执行激活命令。

### 4.2 启动前端（Vue 3）
1. 打开新终端，进入前端目录：
```powershell
cd D:\atmosphereforcast\frontend
```

2. 安装依赖：
```powershell
npm install
```

3. 配置环境变量（可选，默认已指向本地后端）：
```powershell
Copy-Item .env.example .env
```

4. 启动前端开发服务：
```powershell
npm run dev
```

5. 默认访问地址（以终端输出为准）：
- 前端页面: [http://127.0.0.1:5173](http://127.0.0.1:5173)

## 常用接口（开发联调）
- `GET /api/history`：历史空气质量数据
- `GET /api/metrics`：模型误差指标对比
- `GET /api/predict`：未来空气质量预测
