# Zone Relay

[English](README.md) · [合成对照与复现](docs/validation_zh.md) · [事件规则](docs/engine.md) · [MIT](LICENSE)

Zone Relay 把 Frigate 的人员事件转为 Home Assistant 的区域占用和进入提醒，在本地合并位置相近、短暂中断的跟踪。

![合成回放中，A 刚刚消失，B 在同一位置出现，系统只提醒一次](docs/replay-zh.png)

## 先试回放

直接打开单文件 `zone-relay-0.1.1-replay.html`，点击右上角的中文切换按钮。也可以在源码目录用 Python 3.11 或更高版本生成中文版，无需安装依赖。

```sh
python -B src/replay.py --out build/replay --lang zh
```

打开 `build/replay/index.html`。先看第 1、8 个场景，再将保留时间从 4 秒切到 0 秒。两组输入完全相同，前者是同一人换了编号，后者是在同一位置换了人。关掉合并可以避免后者漏报，也会让前者多提醒一次。第 2 个场景展示区域始终有人时如何接收第二次进入提醒。

## 安装到 Home Assistant

需要 Home Assistant Core 2026.12 或更高版本、已配置好的 MQTT 集成，以及正在向同一消息服务发送[人员和区域事件](https://docs.frigate.video/integrations/mqtt/)的 Frigate。按实际配置同步两端时钟。已用 Core 2026.12.0 和 2026.12.4 验证手动安装。其他版本、真实摄像机和 Marketplace 在线安装尚未验证。

1. 先备份 HA 配置。解开 `zone-relay-0.1.1.zip`，将其中的 `custom_components/zone_relay` 复制到 HA 配置目录下的同名位置。使用源码时直接复制同一目录。确认 `configuration.yaml` 旁的 `custom_components/zone_relay/manifest.json` 存在。
2. 重启 HA，进入「设置 → 设备与服务 → 添加集成」，搜索 **Zone Relay**。
3. 输入摄像机编号、区域编号和 MQTT 主题前缀。合成示例使用 `demo_cam`、`entry`、`frigate`。以 Frigate 配置中的原始编号为准，区分大小写。每个区域单独添加，使用 HA 已配置的 MQTT 连接。
4. 在该设备页核对实体。初次启动、调整设置或重连后，要等新的有效观测。移除时先在 HA 删除配置条目。所有区域都删除后，如需卸载文件，仅移除 `custom_components/zone_relay` 并重启。

### 如何接收提醒

- **人员占用**是二元传感器。`on` 表示区域有人或正处于短暂保留期，`off` 表示当前没有活跃或保留的区域轨迹。长时间没有观测时为 `unknown`，明确断线时为 `unavailable`。后两种都不能按无人处理。
- **进入事件**记录最近一次进入。若需要每次提醒，在 HA 的开发者工具中监听 `zone_relay_entry`。按设备页的实际 `event.*` 实体 ID 筛选 `entity_id`，同时可以读到 `decision` 和 `tracks`。请保持事件实体启用。集成自身不向手机发送通知。
- 占用属性 `phase`、`decision` 和 `tracks` 分别表示当前阶段、最近一次有效判断和轨迹数。轨迹数包含保留项，不代表精确人数。`rejoined` 表示接续上一条轨迹，`entered_no_box` 表示位置证据不足，仍触发提醒。

### 哪些情况需要调节

在集成的选项中调整秒数。区域内的跟踪结束后默认保留 **4 秒**。只在新编号出现的时间合理、位置框交并比至少为 0.5、匹配唯一且无活跃轨迹冲突时合并。明确出界后重新进入会再次提醒。设为 **0 秒**可关闭跨编号合并。

默认丢弃早于接收时刻 **15 秒**以上的消息，连续 **180 秒**没有有效观测后转为未知。Frigate 事件并非连续心跳，静止的人也可能长时间没有更新。系统无法确认身份、跨摄像机追踪、识别跌倒或保证安全。请勿单独依赖它作出门禁、医疗或紧急响应决定。

## 本地数据边界

集成只订阅 `<前缀>/events`、`<前缀>/available` 和 `<前缀>/<摄像机>/status/detect`。第一项包含该前缀下所有摄像机的消息，集成收到后按编号和 `person` 筛选。它在内存里短时保存跟踪状态，不读取视频流、请求快照或上传数据，无需额外推理服务。

HA 会保存相机和区域配置，实体名可能包含这些编号，历史记录受 HA 的设置影响。MQTT 服务、调试日志和用户自行配置的通知也有独立的数据留存策略。导出排错信息前请检查内容。集成诊断仅输出状态、健康标记和计数。

## 验证

```sh
python -B -m unittest discover -s tests
```

9 组合成场景共 13 次标注进入，默认设置命中 12 次、重复 1 次、漏报 1 次。测试涵盖正常场景与反例，无法推算真实家庭准确率。详见[对照方法、限制和隔离测试](docs/validation_zh.md)。
