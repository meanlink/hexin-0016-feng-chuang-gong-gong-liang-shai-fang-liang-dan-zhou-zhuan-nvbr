# 风窗 · 公共晾晒房晾单周转

为社区公共晾晒房估计每批织物的挂位窗口，安排候补并在验干交接后自动递补。服务通过 HTTP JSON 接收入住单、挂晒事件和验干记录。

## 使用场景

虚拟客户竹桥里社区合作社为 36 户居民运营 3 处公共室内挂位。两名值班员过去用纸质卡和群消息记挂晒。轻棉和厚丹宁抄着同一归还时间，下雨续挂后下一户仍按照旧时间来，提早取件也没有及时叫号。

上游提供挂位支撑方式、织物含湿净重和现场相对湿度。风窗从同材质和同通风条件的历史完单估计窗口，追踪真实挂位和候补优先级。值班员负责验干、核对取件挂牌并递补下一单，交接后的新时长进入未来估算。

| 角色 | 权限 | 演示账号与密码 |
|---|---|---|
| 管理员 `admin` | 登记挂位、开闭挂位、全部值班操作和读取审计 | `admin` / `admin-hexin-demo` |
| 值班员 `operator` | 录入晾单、挂晒、验干、续挂、取件、撤销 | `operator` / `operator-hexin-demo` |
| 排班观察者 `viewer` | 查公用挂位排队、晾单状态和验干历史 | `viewer` / `viewer-hexin-demo` |

## 北窗一号寒潮班次

1. 08:00 查北窗外排 `BAY-N01`。给 `SLIP-A01` 登记 2250 克棉品，湿度 55%，交给 worker 估计 P50 和 P90。
2. 占用窗开启后按晾单登记实际挂晒。净空受控，每个挂位同时只有一个已预约、挂晒或已验干待取的住户。
3. 08:05 两户一同申请北窗一号。两单均进入候补，按系统发出的候补号顺序等位。未叫号时不能开始挂晒。
4. 08:45 值班员实测第一单湿度读数 28%，记录不通过，拒绝交接。
5. 降雨后延长 45 分钟，所有候补预测窗口后移。一次验湿记录只可用于一次续挂。
6. 09:15 棉品复验读数 11%，切换到可领取。09:18 验牌交接，最早候补立即接管挂位。
7. 09:20 新用户临时撤销，剩余候补依次提升。现场再查时显示新占用人，已取单从实际挂晒到验干的时长也进入历史。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:18365/health
```

接口从 Nginx 网关 `http://127.0.0.1:18365` 或 FastAPI `http://127.0.0.1:19365` 访问，描述位于 `/openapi.json`。Docker 同时启动 HTTP 网关、FastAPI 服务、Python worker、PostgreSQL 16 和 Redis 7。数据库监听宿主机端口 17865，持久保存晾单、测次、候补和任务。Redis 支持 worker 心跳。

```sh
curl -fsS -X POST http://127.0.0.1:18365/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"operator","password":"operator-hexin-demo"}'
```

获得 `access_token` 后在受保护请求传入 `Authorization: Bearer <token>`。示例业务入口如下。

| 动作 | API |
|---|---|
| 查看挂位和候补时段 | `GET /bays`、`GET /bays/{bay_code}/schedule` |
| 提交晾单和读取估算结果 | `POST /bays/{bay_code}/requests`、`GET /jobs/{id}`、`GET /slips/{slip_code}` |
| 实挂、验干、登记续挂 | `POST /slips/{slip_code}/hang`、`POST /slips/{slip_code}/checks`、`POST /slips/{slip_code}/extend` |
| 取消候补或未挂单；验干后取件 | `POST /slips/{slip_code}/withdraw`、`POST /slips/{slip_code}/handover` |
| 住户提前取走挂着的衣物（撤挂） | `POST /slips/{slip_code}/unhang`、`GET /slips/{slip_code}/unhang` |
| 查历史覆盖，设置空挂位开闭 | `GET /drying-observations/coverage`、`PATCH /bays/{bay_code}/availability` |

Compose 支持 `GATEWAY_PORT`、`BACKEND_PORT`、`DB_PORT`、`DB_PASSWORD`、`JWT_SECRET`、`SEED_DEMO` 及三个 `DEMO_*_PASSWORD`。本地调试可安装 `backend/requirements.txt`，将 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 指向本机服务，再从 `backend/` 启动 `uvicorn main:app` 和 `python -m core.queue_worker`。使用 `docker compose down` 停服时会保留业务卷。

## 预测及候补口径

- 估计从同材质、同通风分组取最多 350 条完单。重量和当天相对湿度用高斯距离加权，单位尺度分别为 1250 克和 14 个百分点。合格历史少于 20 条、局部有效样本少于 12 条或输入离已有测次过远时，worker 返回带原因的任务失败。
- 模型在对数分钟上使用加权高斯核密度估计。带宽用加权标准差和有效样本数计算，并设 0.08 下限。求出累积分布的中位数和第九十分位后指数还原，再向上按整分钟取整。预测响应包含有效样本量、带宽和训练观察摘要。
- 预约按 P90 初设窗口，开始实挂后按实挂时刻重算。候补顺序遵循候补号，预估窗口依次从当前挂位预计清空时刻向后推。湿检后的续挂会推迟后续预计窗口。提前验干和取件时按真实清空时刻释放并递补。
- 验干读数阈值为演示测量口径，用于本项目状态控制。只用实挂到首次通过验干的时长更新历史，过长的养护记录不能直接成为普通干燥样本。

## 撤挂口径

住户等不及、提前把仍在挂位上的衣物取走时，值班员提交撤挂（`POST /slips/{slip_code}/unhang`，带事件时刻）。

- 撤挂时刻不得早于实挂时刻，也不得早于最后一次湿检时刻；只接受仍在挂（`hanging`）的晾单。已通过验干（`ready`）的单子只能验牌交接，撤挂与验干/取件互斥，以先入账的事件为准，后到者返回 409。
- 撤挂按其事件时刻腾出挂位，最早候补立即按候补号递补接管。撤挂重试是幂等的：返回同一条撤挂事件，不重复叫号、不重复记样本。
- 撤挂不产生已知晾干时长，只记录一条删失下限：实挂到最后一次测出未干的时长（`lower_bound_minutes`）。从未湿检过也照样放位，下限记 0。下限观察以 `is_censored=true`、`source_event='unhang'` 入库，不参与 KDE；KDE 仍只使用完单交接产生的已知晾干时长（`is_censored=false`）。
- P90 估不出时（合格历史少于 20 条、局部有效样本少于 12 条或输入离测次过远），任务落为 `failed` 并在 `error` 写明原因，不建晾单、不占挂位、不发候补号。

## 本地测试

`tests/` 用嵌入式 PostgreSQL（首次运行自动下载本机架构的 PG 二进制）和 fakeredis 跑真实迁移与 HTTP 端到端，不依赖 docker：

```sh
pip install -r requirements-dev.txt
python -m pytest
```

## 目录和许可

`backend/domain/` 定义挂位、挂晒、候补、验干、续挂和 KDE 领域代码，`backend/migrations/` 持久化这些状态。场地通风、织物和晾单状态由 `domain/vocabulary.py` 与 `010_rack_occupancy.sql`、`040_drying_observations.sql` 约束。候补和验干状态分别在 `020_waiting_tickets.sql` 和 `030_dryness_checks.sql`。网关配置位于 `gateway/`。许可为 MIT，见 [LICENSE](LICENSE)。
