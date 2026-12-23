# 活进程运行时表面

> 参考 PrivateCommerce 的 `/health/ready` `routeInventory` 与 OpenAPI 双向核对。  
> 解决“静态导入的 app 与真正提供服务的进程不是同一套路由”的问题。

## 1. 合同

`EXECUTION/RUNTIME_SURFACE.json`：

```json
{"schema_version":"1.0","applicability":"REQUIRED",
 "inventory_command":["python3","-I","scripts/route_inventory.py"],
 "openapi_path":"artifacts/openapi.json",
 "identity_fields":["build_commit","run_id","instance_id"],
 "allowed_non_business":[{"path":"/health/live","methods":["GET"]}],
 "timeout_seconds":30}
```

`inventory_command` 必须从**实际运行进程**输出：

```json
{"identity":{"build_commit":"...","run_id":"...","instance_id":"..."},
 "routes":[{"path":"/api/x","methods":["GET"]}],
 "openapi":{}}
```

## 2. 硬规则

1. skill 不 import 项目 app，只运行项目声明的命令。
2. 路由必须有非空 path/methods；方法大写且受支持。
3. 每个路由必须属于已批准业务路由或明确 allowed non-business。
4. 隐藏路由（不在声明/OpenAPI 中）、重复 method/path、空 methods 全部拒绝。
5. OpenAPI 与活清单双向一致；只多不少、只少不多都拒绝。
6. 身份必须绑定当前 commit/run；命令输出的身份与当前不符拒绝。
7. 非 HTTP/UI 形态可 `NOT_APPLICABLE`，但必须写事实理由。
8. 静态 schema、离线原型、mock 服务不能替代活进程证据。

## 3. 工具

`checks/runtime_surface_check.py verify --root . --commit <sha> --run-id <id>`。
