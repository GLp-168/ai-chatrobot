# AI ChatRobot 项目架构决策

## 请求生命周期

一次聊天请求依次经过 Router、ChatService、Memory、PromptManager、Provider 和大模型。Router 只处理 HTTP 协议；ChatService 负责工作流编排；Provider 只负责把应用领域对象翻译为模型厂商协议。各层保持单一职责，新增能力时通过插入生命周期节点完成演进。

## Memory 的边界

Memory 按 conversation_id 隔离并保存用户可见的对话事实，包括用户消息和模型最终回复。System Prompt 属于应用配置，不写入 Memory。模型产生的工具调用、工具参数和工具执行结果是一次请求内部的临时轨迹，也不写入 Memory，避免底层执行细节污染后续对话上下文并持续消耗 Token。

正式运行使用 SQLiteChatMemory 持久化会话，服务重启后可以按原 conversation_id 恢复历史。用户消息和模型最终回复通过 append_turn 在同一个数据库事务中写入，模型或工具执行失败时不会留下半轮记录。ChatMemory 仍作为线程安全的内存实现保留，主要用于单元测试和轻量场景。

SQLiteChatMemory 与 ChatMemory 都实现 ConversationMemory 协议。ChatService 只依赖该协议，不依赖具体数据库，因此未来可以替换为 PostgreSQL 或其他共享存储，而不重写聊天工作流。

如果未来需要排查问题或满足合规要求，工具轨迹应进入独立的 Tool Execution Log。审计日志和聊天记忆具有不同的保留周期、查询方式与访问权限，不能混用同一个存储模型。

## PromptManager 的职责

PromptManager 将 System Prompt 与最近聊天历史组合成发送给模型的最终消息列表。它负责上下文裁剪，但不保存聊天记录，也不调用模型。当前版本按消息条数限制历史；未来可以替换为 Token 预算和历史摘要策略，而不修改 Router、Memory 或 Provider。

## Tool Calling 的安全边界

模型生成的工具名称和参数始终是不可信输入。系统只允许执行 ToolRegistry 中显式注册的工具，不使用 eval，不允许模型指定 Python 模块、函数或系统命令。参数错误会转换为结构化工具结果；未知内部异常不会原样暴露给模型。

单次请求最多执行有限轮工具调用，防止模型重复请求形成无限循环。当前工具轨迹只存在于请求内存中，最终用户可见回答才会进入 Memory。

## Knowledge RAG 的定位

知识库检索通过 search_knowledge_base 工具按需触发。普通聊天不强制检索；涉及项目私有知识、架构决策或内部文档时，模型应调用知识工具。检索结果必须携带 source 和 chunk_id，最终回答应引用这些真实来源，不能伪造不存在的文档。

## 可观测性的边界

每个 HTTP 请求由服务端生成 request_id，并通过上下文变量自动关联该请求产生的应用日志。日志采用 JSON 格式，记录路由、状态码、各生命周期节点耗时、模型调用次数、工具名称和 Token 用量，但不记录用户消息、完整 Prompt、工具参数、工具结果或模型回答。日志是运行证据，不是第二份聊天数据库。

Provider 负责把厂商 Token 数据转换为统一 TokenUsage；ChatService 负责聚合一次请求中多轮模型与工具调用的用量。HTTP 中间件不理解模型概念，Provider 也不依赖 FastAPI，因此未来可以分别接入 OpenTelemetry 链路和不同模型厂商。

## 流式响应的一致性

流式聊天使用 POST /chat/stream 返回 Server-Sent Events。Provider 把厂商 chunk 转换为内容、工具调用和 Token 用量三类领域增量；ChatService 负责重组工具参数、执行工具闭环，并向传输层输出 conversation、delta、usage、done 或 error 事件。SSE 编码留在 Router，Service 不依赖 HTTP 协议。

模型生成完整回答后，ChatService 才通过 append_turn 原子保存用户消息和最终回复。客户端中途断开、模型流中途失败或工具循环超限时都不写入 Memory。HTTP 响应开始后状态码无法再改变，因此流运行期错误使用 error 事件表达，真实异常只写入服务端日志。done 事件表示最终回答已经成功持久化。

## 前端会话状态的边界

浏览器工作台通过 fetch 和 ReadableStream 消费 POST /chat/stream，不使用只支持 GET 的原生 EventSource。模型输出始终通过 textContent 作为纯文本渲染，不能直接写入 innerHTML。前端只有收到 done 事件后才把新 conversation_id 加入本地会话索引；error、客户端取消或流意外结束都显示为未保存状态。

浏览器 localStorage 只保存 conversation_id、显示标题和更新时间，聊天正文仍以服务端 Memory 为唯一事实来源。当前没有用户身份和授权模型，因此后端不能提供列出全部会话的接口，否则任意客户端可能读取其他人的会话。引入认证后，可以把本地索引演进为按 user_id 查询的服务端会话列表。

## 模型调用韧性与错误边界

模型调用失败不是 Router、Service 或前端各自定义的异常，而是 Provider 转换出的 `ModelProviderError`。Provider 使用 OpenAI SDK 的超时和传输重试能力处理网络错误、429 与 5xx；重试发生在请求尚未形成应用结果的边界，不重跑整个 ChatService 工作流，因此不会重复执行工具或数据库写入。空响应等无效模型结果只进行有限的 Provider 层重试，耗尽后转换为稳定领域错误。

普通 HTTP 请求通过全局异常处理器返回统一的 `code`、安全 `message`、`retryable` 和对应状态码：超时为 504，限流为 429，服务不可用为 503，认证/请求/响应问题为 502。供应商原始异常只进入服务端日志，不能把密钥、URL 或厂商响应正文返回给客户端。

SSE 响应一旦发送首个事件，HTTP 状态码就无法修改。因此流式运行期的模型错误沿用相同领域错误码，以 `error` 事件发送；客户端可以复用普通请求的错误处理逻辑。流中途失败、客户端取消或工具闭环失败都不会写入 Memory，`done` 只代表完整回答已经持久化。流已经产生可见 delta 后不做应用层自动重试，避免重复输出；未来可以在 Provider 边界加入指数退避、熔断器、Fallback Provider 和全链路 deadline，而无需改动 ChatService 的业务语义。

## 应用启动与资源生命周期

`import app.main` 只创建 FastAPI 路由表，不读取部署配置，也不创建模型 SDK、数据库或知识索引。Uvicorn 进入 lifespan 后才加载 `.env`，把环境变量转换成不可变 Settings 快照，再由 ApplicationContainer 统一装配 Provider、Memory、PromptManager、ToolRegistry 和 ChatService。业务层只接收已经构造好的依赖，不能自行读取环境变量或选择正式基础设施。

应用完成装配后才把 ready 状态设为 true；关闭时先撤销 ready，再按照资源创建顺序的反向释放连接池。`/health/live` 只表示 Python 进程仍可响应，不能依赖下游；`/health/ready` 表示当前实例已经具备处理聊天请求的条件。旧 `/health` 保留为 readiness 的兼容入口。

目前 Container 只需要关闭模型 SDK 的 HTTP 连接池，因为 SQLite 使用短连接，知识索引是纯内存对象。以后接入 PostgreSQL 连接池、向量数据库、消息队列或 OpenTelemetry exporter 时，只需在组合根登记新的资源，不需要把启动和关闭逻辑散落到 Router 或 Service。
