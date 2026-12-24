# Workflow 目录接口

按 AEMP《11-已有能力关联接口契约》新增 `GET /api/v2/workflow/list`。
使用现有 v2 Bearer 鉴权，要求 `workflow:read`，支持服务身份与受控委托；无需登录 Cookie。

| 参数 | 约束 |
| --- | --- |
| name | 可选，名称模糊查询，最多 100 字符 |
| tag_id | 可选，整数标签 ID |
| status | 可选，1 下线 / 2 在线；省略则包含两种状态 |
| page_size | 默认 100，范围 1..100 |
| cursor | 可选，原样传回上一页 next_cursor |

响应示例：

```json
{"status_code":200,"status_message":"SUCCESS","data":{"data":[{"id":"22222222222242228222222222222222","name":"资料分析流程","status":2,"flow_type":10,"description":"文本资料分析"}],"page_size":100,"has_more":false,"next_cursor":null}}
```

路由复用 `WorkFlowService.get_all_flows_envelope`，固定 `flow_type=10`、`managed=False`、
`action=use`，按当前凭证权限身份及租户查询，不接受切换到 edit/visible 的查询参数。
沿用服务的 `(update_time, id)` 排序与游标编解码。空目录返回成功；鉴权、授权、
无效游标及依赖异常沿现有 v2 错误处理返回，不转换为空目录。
响应限定为 id/name/status/flow_type/description，不暴露节点配置及管理字段。

## 验证

隔离 HTTP 契约测试：

```powershell
cd src/backend
python -m pytest --confcutdir=test/open_api test/open_api/test_workflow_list.py
```

该测试执行生产路由函数及响应模型，替换身份加载和业务服务边界，验证参数边界、
筛选透传、固定 use 语义、分页信封、展示字段、错误透传及 scope 注册。
完整依赖环境还应运行既有 `test/api/test_workflow_list_cursor.py`、
`test/api/test_workflow_list_visible_first.py` 和 `test/open_api/test_dependencies.py`。
2026-10-22 本地验证：新增隔离 HTTP 测试 18 项、scope 测试 4 项、
既有游标协议静态测试 8 项全部通过，Ruff 检查通过。
未启动数据库、OpenFGA、模型及完整后端，隔离测试不替代真实授权验收。
真实验收需以普通身份确认：无 use 权限的流程不出现、其他租户流程不出现、
同一更新时间的多页结果完整无重复、撤权后消失，以及下线状态为 1。

## 执行入口核验记录

本次只新增目录接口。核验发现：

- Workflow invoke 已显式检查 use；`PublishedWorkflowService.get_workflow` 本身仅检查存在性与类型，
  仍需在执行链路验收下线阻断行为。
- 助手 completions 经 `PublishedAssistantService.complete` 调用详情服务，
  详情服务检查 visible，当前 complete 入口未显式检查 use/在线状态。
  因此本次不将助手执行权限及下线阻断宣称为已验证通过，需另行修复并验收。
