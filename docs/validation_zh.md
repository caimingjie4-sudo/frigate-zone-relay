# 复现与判断边界

[English](validation.md) · [安装](../README_zh.md) · [事件规则](engine.md)

## 查看输入

在仓库根目录使用 Python 3.11 或更高版本。

```sh
python -B -m unittest discover -s tests
python -B src/replay.py --out build/replay --lang zh
```

离线打开 `build/replay/index.html`。可以中英文切换，选择 0、2、4、8 秒保留时间，用左右键逐步查看合成输入。播放按步骤压缩时间，时间标记为每个场景开始后的秒数。`report.json` 保存完整输入和结果，`events.csv` 保存逐步判定。

[场景定义](../examples/scenarios.json)中，`t` 为接收时刻，`source` 可指定更早的来源时刻，`x` 为合成框的左边界。`exit` 生成 `current_zones` 为空的更新。第一个人员消息见 [entry.json](../examples/entry.json)。回放使用固定的历史时钟，请勿把这些消息发给真实服务。

事件按 [Frigate MQTT 说明](https://docs.frigate.video/integrations/mqtt/)构造用到的字段。每个场景使用独立引擎，运行时只输入合成消息、保留标记和接收时刻。`truth`、访问编号和证据缺失标记只用于计分。

## 默认保留 4 秒时的结果

| 提醒规则 | 命中 / 13 | 重复 | 漏报 | 无对应 |
|---|---:|---:|---:|---:|
| 每个跟踪编号一次 | 12 | 2 | 1 | 0 |
| 每条符合条件的活动记录一次 | 9 | 0 | 4 | 0 |
| 摄像机静默 120 秒后再提醒 | 9 | 0 | 4 | 0 |
| Zone Relay | 12 | 1 | 1 | 0 |

7 个功能场景合计标注 10 次进入，Zone Relay 全部命中，未发生重复。两个反例又增加 3 次进入，造成 1 次漏报和 1 次重复。4 个证据缺失采样点都没有被误判为无人。和按编号提醒相比，全部 9 个场景共少重复 1 次。两者各漏报 1 次，发生在不同场景。

- 按编号和静默规则均从关闭合并后的有效进入开始判断。前者只对每个跟踪编号提醒一次。后者首次提醒后，每次合格进入都重新开始计时，直到摄像机静默 120 秒才恢复提醒。它模拟了 [sam2kb 蓝图](https://github.com/sam2kb/frigate-ai-notification-blueprint)的按摄像机归并思路。
- [Frigate 通知指南](https://docs.frigate.video/guides/ha_notifications/)推荐从 `reviews` 开始。对照规则对包含目标区域和人员的合成告警活动每条提醒一次。场景事先指定同一段活动的检测记录共用一个编号。未运行真实检测器或第三方蓝图。
- 同一次进入的第一条提醒记命中，后续记重复。没有匹配提醒的进入记漏报，没有对应进入的提醒单列为无对应。只有 Zone Relay 输出占用状态，证据缺失采样点显示 `clear` 才计为误判无人。
- 首个消息的脚本到达时间比标注的进入时间晚 **200 毫秒**，各规则已命中的首次提醒延迟中位数和最大值均为 200 毫秒。未计入视频处理、HA 调度或手机送达时间。

第 1 与第 8 个场景的消息完全相同，人员是否更换的真值却不同。仅凭这些观测无法同时答对。第 9 个场景缺少位置框，保留提醒会导致重复。实际效果取决于区域画法、镜头运动、时钟和上游跟踪器，不能用这里的数字推断真实家庭准确率或安全性。

## 隔离集成测试

在独立 Linux 测试环境使用 Python 3.14，保证 `PATH` 中有 Mosquitto 2。请使用单独的虚拟环境，远离正在使用的 HA 实例。安装依赖需要网络。测试使用临时配置、精简启动项的真实 Core 加载器和短时运行的本机 MQTT 服务，拒绝对外套接字连接，只发送合成事件。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install homeassistant==2026.12.4 paho-mqtt==2.1.0 aiohasupervisor==0.11.0 zeroconf==0.154.0 ifaddr==0.2.0
python -I -B tests/ha_smoke.py
```

将 `2026.12.4` 替换为 `2026.12.0` 并在另一套干净环境复验最低测试版本。覆盖 MQTT 前置条件、重复配置、选项、两个实体、保留和非法消息、轨迹接续、多人同时出现、诊断、检测中断、消息服务重启、超时、重载和移除。主动关闭 Mosquitto 时会有一次断线告警。断言失败或记录错误都会使测试失败。脚本输出的一次发布到 HA 事件总线耗时只用于检查测试链路。

## 本地打包

在干净的 Git 检出目录运行 `python -I -B src/package_release.py`。`dist/` 中生成安装包、源码包、单文件双语回放和 `SHA256SUMS`。安装包仅含一个集成目录。Marketplace 在线安装与公开目录审核需单独核实。
