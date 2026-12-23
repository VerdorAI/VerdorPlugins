# 时序图与状态图语法参考（`sequence`）

## 时序图（`sequenceDiagram`）

```mermaid
sequenceDiagram
  participant User as 用户
  participant App as 工作台
  participant Plugin as 流程图插件

  User->>App: 打开流程图产物
  App->>Plugin: 请求预览视图
  Plugin-->>App: 返回声明式预览卡片
```

## 状态图（`stateDiagram-v2`）

```mermaid
stateDiagram-v2
  [*] --> Draft: 创建草稿
  Draft --> Validated: 校验通过
  Validated --> Published: 保存版本
  Published --> Draft: 发起修订
```

## 编写要点

1. 时序图优先显式声明 `participant` 别名，让多角色交互更易阅读。
2. 状态图使用 `stateDiagram-v2` 声明头以获得更稳定的分支与嵌套状态支持。
