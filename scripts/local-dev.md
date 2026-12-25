# Windows 本地开发

在项目根目录用 PowerShell 执行。需要 Docker Desktop 的 BiSheng 3.2 容器、Windows Python 3.11、uv、Node 和 pnpm。API 和前端直接在 Windows 上运行，不需要 WSL。

首次安装依赖

```powershell
uv sync --directory src/backend --python 3.11 --frozen
pnpm --dir src/frontend install --frozen-lockfile
```

日常使用

```powershell
.\scripts\local-dev.ps1 check    # 备用端口检查，不停容器
.\scripts\local-dev.ps1          # 前台运行，Ctrl+C 退出并恢复原来运行的容器
.\scripts\local-dev.ps1 restore  # 异常退出后手动启动两个容器
```

管理端 http://127.0.0.1:3001/ ，用户端 http://127.0.0.1:4001/workspace/ ，API http://127.0.0.1:7860/health 。检查模式依次使用 13001、14001、17860。

脚本读取本机 bisheng-backend 的挂载文件和环境变量。要求 MySQL、Redis、Milvus、Elasticsearch、OpenFGA、MinIO 分别映射到 13306、6379、19530、9200、8080、9100。检查和开发都使用现有数据库与队列，写入会保留。只在可信开发环境运行。

Worker 仍执行镜像代码。依赖容器内网的代码沙箱和 Runtime Manager 需要另行配置。切换前先结束正在使用前后端的会话。

启动时脚本从 Docker 挂载文件生成临时配置和密钥副本，退出后清理。请保护好原部署目录的访问权限。Windows 仅允许当前用户拥有密钥副本，访问者限本人、文件所有者、SYSTEM 和本机管理员。Linux UID 隔离执行器无法在 Windows 上运行。
