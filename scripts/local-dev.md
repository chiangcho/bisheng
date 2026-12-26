# Windows 本地开发

在项目根目录用 PowerShell 执行。需要 Docker Desktop 的 BiSheng 3.2 容器、Windows Python 3.11、uv、Node 和 pnpm。API 和前端直接在 Windows 上运行，不需要 WSL。

首次安装依赖

```powershell
uv sync --directory src/backend --python 3.11 --frozen
pnpm --dir src/frontend install --frozen-lockfile
```

日常使用

```powershell
.\scripts\local-dev.ps1 check    # 备用端口启动本地服务，检查完成后自动退出，不停容器
.\scripts\local-dev.ps1          # 停止前后端容器，前台运行本地服务，Ctrl+C 退出，不恢复容器
.\scripts\local-dev.ps1 restore  # 启动前后端两个容器
```

普通启动仅停止正在运行的 `bisheng-backend` 和 `bisheng-frontend` 容器，其他依赖容器保持运行。正常退出或异常退出均不自动恢复容器；需要切回 Docker 部署时，执行 `restore`。检查模式下出现 `OK` 后终止本地服务进程属于正常行为。

管理端 http://127.0.0.1:3001/ ，用户端 http://127.0.0.1:4001/workspace/ ，API http://127.0.0.1:7860/health 。检查模式依次使用 13001、14001、17860。

脚本设置 `BISHENG_DEV_EMBED=1`，管理端可同时从根路径和 AEMP 的 `/bisheng/` 入口访问。AEMP 转发 HTTP 和 WebSocket 到 3001 时去掉 `/bisheng`，与 Docker 部署一致。请留空 `VITE_BASE_URL`，显式设置会优先使用固定前缀。检查模式还会模拟去掉前缀后的页面和脚本请求。

脚本读取本机 bisheng-backend 的挂载文件和环境变量。要求 MySQL、Redis、Milvus、Elasticsearch、OpenFGA、MinIO 分别映射到 13306、6379、19530、9200、18082、9100。检查和开发都使用现有数据库与队列，写入会保留。只在可信开发环境运行。

Worker 仍执行镜像代码。依赖容器内网的代码沙箱和 Runtime Manager 需要另行配置。切换前先结束正在使用前后端的会话。

启动时脚本从 Docker 挂载文件生成临时配置和密钥副本，退出后清理。请保护好原部署目录的访问权限。Windows 仅允许当前用户拥有密钥副本，访问者限本人、文件所有者、SYSTEM 和本机管理员。Linux UID 隔离执行器无法在 Windows 上运行。
