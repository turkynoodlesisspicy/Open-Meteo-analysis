# 项目概览
[cite_start]本项目是一个空气质量分析与预测系统 [cite: 6][cite_start]。系统通过采集、处理历史空气质量数据（如 AQI、PM2.5、PM10），分析污染状况并预测短期变化趋势 [cite: 25, 28]。

## 技术栈规范
- [cite_start]**数据抓取与机器学习**: Python [cite: 27] (使用 Pandas 处理数据，Scikit-learn 建立预测模型)
- **后端**: Python FastAPI 或 Flask (最适合直接调用 Python 算法模型)
- [cite_start]**前端**: Vue.js 或 React + ECharts (用于绘制折线图和柱状图等数据可视化) [cite: 40]
- **数据库**: MySQL 或 PostgreSQL

## 核心开发原则 (Vibecoding 守则)
1. [cite_start]**理解先行**: 在修改代码前，必须先理清空气质量指标的归一化处理逻辑及模型输入输出格式 [cite: 29]。
2. **职责分离**: 
   - 数据抓取与预测模型由 `ml-data-engineer` 负责。
   - 接口与业务逻辑由 `backend-architect` 负责。
   - 网页界面和图表交互由 `frontend-ui-expert` 负责。
3. [cite_start]**分阶段验证**: 务必对不同预测模型（线性回归、决策树等）的误差指标进行对比与测试验证 [cite: 42, 47]。