FROM node:22-slim AS fe
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=fe /app/frontend/dist /app/frontend/dist
ENV NBA_EDGE_DATA_URL="https://github.com/BrettParke/nba-edge/releases/download/data/nba_edge.sqlite"
EXPOSE 8000
CMD ["python", "-m", "nbaedge", "serve", "--host", "0.0.0.0", "--port", "8000"]
