# 流程图与架构图语法参考（`flowchart`）

## 声明方向

- `flowchart TD`：自上而下，适合审批流、状态流转与层级架构。
- `flowchart LR`：自左向右，适合数据管道、CI/CD 流水线与请求链路。

## 节点与分组示例

```mermaid
flowchart LR
  subgraph Client["客户端"]
    A["桌面端工作台"]
  end
  subgraph Core["执行核心"]
    B["产物服务"]
    C{"类型校验"}
  end
  A -->|"提交变更"| B
  B --> C
  C -->|"通过"| D["生成新版本"]
  C -->|"未通过"| E["返回修正建议"]
```

## 编写要点

1. 节点 ID 建议使用简短英文或数字标识（如 `step1`、`gateway`），展示文案放在双引号内。
2. 含括号、斜杠或冒号的标签必须加双引号，避免解析歧义。
3. 每个 `subgraph` 必须配对独立的 `end` 结束行。
