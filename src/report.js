"use strict";
const $ = (id) => document.getElementById(id);
const data = JSON.parse($("data").textContent);
const labels = {
  offline: ["Offline replay", "离线回放"],
  title: ["When should a visit trigger an alert?", "什么时候该提醒一次？"],
  subtitle: [
    "Explore zone occupancy and entry events with nine synthetic scenarios.",
    "用 9 个合成场景，查看区域占用、进入提醒和误判。",
  ],
  results: ["Compare rules", "查看规则对照"],
  scenarios: ["Scenarios", "回放场景"],
  standard: ["Functional cases", "功能场景"],
  boundary: ["Known limits", "已知反例"],
  synthetic: ["Synthetic diagram", "合成示意图"],
  grace: ["Hold after loss", "丢失后保留"],
  default: ["Reset to 4s", "重置为 4 秒"],
  play: ["Play", "播放"],
  pause: ["Pause", "暂停"],
  replay: ["Replay", "重播"],
  prev: ["Previous step", "上一步"],
  next: ["Next step", "下一步"],
  seek: ["Replay step", "消息步进"],
  dot: ["Each dot is one alert", "每个圆点代表一次提醒"],
  steps: ["One column per step · time in seconds", "每列一步 · 上方标注秒数"],
  packetTitle: ["Inspect synthetic input", "查看这一步的合成输入"],
  compare: ["Rule comparison", "提醒规则对照"],
  view: ["Sample", "范围"],
  rule: ["Rule", "规则"],
  hits: ["Matched", "命中"],
  missed: ["Missed", "漏报"],
  duplicate: ["Extra", "重复"],
  unmatched: ["Other", "无对应"],
  method: ["How to read these numbers", "这些数字怎么算"],
  method1: [
    "Each scenario starts fresh. An entry in the script is matched at most once. Further alerts for it are extra. An entry with no alert is missed. Other alerts have no matching entry. The two counterexamples are included in the default totals.",
    "场景之间清空状态。每次标注进入只匹配第一次提醒，再次提醒计为重复。没有匹配到提醒的进入计为漏报。没有对应进入的提醒单独统计。默认汇总包括两个反例。",
  ],
  method2: [
    "The controls issue one alert per track ID, one per qualifying synthetic review ID, or one until the camera has been quiet for 120 seconds. The track and timer rules share the same entry checks with merging off. These small simulations only compare grouping choices.",
    "对照规则分别按每个跟踪编号、每条合成的 Frigate 活动记录、每台摄像机静默 120 秒后再次提醒。编号和静默规则共用关闭合并后的进入判断。这些是分组规则模拟，未运行第三方蓝图。",
  ],
  method3: [
    "Playback advances by packet or timer step. Every first packet is scripted to arrive 200 ms after its entry. The gap check tests only whether Zone Relay ever showed clear during a marked loss of evidence. The rules make no identity claims.",
    "播放按消息或计时步骤前进，间隔有压缩。首次进入到消息到达固定相隔 200 毫秒。失联检查只看 Zone Relay 是否在标注的证据缺失点显示无人。位置框不能确认人的身份。",
  ],
  safety: [
    "Synthetic examples only · No connection to cameras or your home",
    "全部为合成示例 · 未连接摄像机或家庭设备",
  ],
  all: ["All 9 scenarios", "全部 9 个场景"],
  current: ["This scenario", "当前场景"],
  onlyCore: ["7 functional cases", "7 个功能场景"],
  onlyEdge: ["2 counterexamples", "2 个反例"],
  relay: ["Zone Relay", "Zone Relay"],
  review: ["Review ID", "按活动记录"],
  track: ["Track ID", "按跟踪编号"],
  quiet: ["Quiet 120s", "静默 120 秒"],
  radio: ["Hold duration", "保留时长"],
  occupied: ["Occupied", "有人"],
  holding: ["Holding", "暂时保留"],
  clear: ["Clear", "无人"],
  unknown: ["Unknown", "未知"],
  unavailable: ["Unavailable", "不可用"],
  tick: ["Timer", "计时检查"],
  online: ["MQTT online", "MQTT 已连接"],
  offlineOp: ["MQTT offline", "MQTT 断开"],
  end: ["Track ended", "跟踪结束"],
  update: ["Track update", "位置更新"],
  exit: ["Crossed out", "离开区域"],
  new: ["New track", "新跟踪编号"],
  missing: ["Box missing", "缺少位置框"],
  waiting: ["Waiting for evidence", "等待有效观测"],
  lost: ["Connection lost", "连接已中断"],
  blank: ["No active tracks", "区域内无活动轨迹"],
  line: ["Time · s", "时间 / 秒"],
};
const explanations = {
  awaiting_event: [
    ["Waiting for data", "等待观测"],
    [
      "A connection alone says nothing about who is present.",
      "已经连上消息服务。区域内是否有人，还要等新的人员事件。",
    ],
  ],
  entered: [
    ["Send one alert", "触发一次提醒"],
    [
      "A new arrival or a fresh crossing was observed. This works even when occupancy is already on.",
      "发现新的进入。即使占用传感器已经开启，也可以单独触发提醒。",
    ],
  ],
  inside: [
    ["Keep occupancy on", "继续显示有人"],
    [
      "The track is inside. There is no new crossing to report.",
      "新观测说明人还在区域内，没有新进入的证据。",
    ],
  ],
  exited: [
    ["Track left the zone", "确认离开区域"],
    [
      "The track is now outside. Other active or held tracks can keep the sensor on.",
      "跟踪目标已经出界。其他活跃或保留的轨迹仍会维持占用。",
    ],
  ],
  track_ended: [
    ["Wait briefly", "短暂保留占用"],
    [
      "Tracking ended inside the zone. Allow time for a nearby track to appear.",
      "跟踪在区域内结束。保留一小段时间，等待附近可能出现的新编号。",
    ],
  ],
  holding_expired: [
    ["Hold expired", "保留时间已到"],
    [
      "The hold ran out. Any remaining active track still counts.",
      "短暂保留结束。如有其他活跃轨迹，仍然显示有人。",
    ],
  ],
  rejoined: [
    ["Merge · no alert", "合并轨迹，不再提醒"],
    [
      "The new box overlaps a single recent track. This estimates continuity without identifying anyone.",
      "新位置框与一条刚结束的轨迹重叠。系统推测跟踪恢复，无法据此确认身份。",
    ],
  ],
  entered_no_box: [
    ["Alert without a box", "位置缺失，保留提醒"],
    [
      "There is no box to compare. This new ID can cause an extra alert.",
      "新编号没有可比较的位置框，仍然提醒。这样可能会重复一次。",
    ],
  ],
  event_retained: [
    ["Skip a retained packet", "跳过保留消息"],
    [
      "The broker delivered a stored event when a client subscribed.",
      "订阅时收到消息服务保留的旧事件，忽略这条消息。",
    ],
  ],
  event_out_of_order: [
    ["Skip a repeated or late packet", "忽略重复或乱序消息"],
    [
      "This ID already has an observation at the same or a later point in its history.",
      "这个编号已有同一时刻或更新的记录，保留最新判断。",
    ],
  ],
  event_old: [
    ["Skip an old event", "忽略过期事件"],
    [
      "The source time is more than 15 seconds behind receipt.",
      "事件生成到接收超过 15 秒，忽略这条消息。",
    ],
  ],
  event_before_reset: [
    ["Skip a buffered event", "丢弃断线期间的旧包"],
    [
      "The observation predates recovery. Wait for evidence from after the reconnect.",
      "事件生成于恢复连接之前。继续等待重连之后的新观测。",
    ],
  ],
  broker_offline: [
    ["Suspend decisions", "暂停判断"],
    [
      "The MQTT connection was lost. Treat occupancy as unavailable.",
      "消息服务断开，传感器不可用。此时不能判断无人。",
    ],
  ],
  stale: [
    ["Evidence expired", "观测已经过期"],
    [
      "There has been no fresh observation for 180 seconds. Occupancy is unknown.",
      "已经 180 秒没有新观测，原先的占用判断失效。",
    ],
  ],
};
const names = ["track", "review", "quiet", "relay"];
let lang = document.documentElement.lang === "zh" ? 1 : 0;
let selected = 0,
  index = data.cases[0].focus,
  grace = data.grace,
  group = "all",
  timer = 0;
const tr = (key) => labels[key][lang];
const pick = (en, zh) => (lang ? zh : en);
const two = (x) => String(x).padStart(2, "0");
const current = () => data.cases[selected];
const run = () => current().runs[grace];
function element(tag, text, cls) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== null) n.textContent = text;
  return n;
}
function button(text, cls, handler, title) {
  const b = element("button", text, cls);
  b.type = "button";
  b.onclick = handler;
  if (title) {
    b.title = title;
    b.setAttribute("aria-label", title);
  }
  return b;
}
function buildLabels() {
  document.documentElement.lang = pick("en", "zh-Hans");
  document.title = "Zone Relay · " + tr("title");
  document.querySelectorAll("[data-t]").forEach((n) => (n.textContent = tr(n.dataset.t)));
  $("lang").textContent = pick("中文", "English");
  $("lang").lang = pick("zh-Hans", "en");
  $("caseCount").textContent = two(data.cases.length);
  $("version").textContent = "Zone Relay  " + data.version;
  $("caseList").replaceChildren();
  $("choose").replaceChildren();
  const core = data.cases.findIndex((c) => c.boundary);
  data.cases.forEach((c, i) => {
    if (i === 0 || i === core)
      $("caseList").append(
        element(
          "div",
          tr(c.boundary ? "boundary" : "standard"),
          "group-label" + (c.boundary ? " warn" : "")
        )
      );
    const b = button(null, "case-btn", () => select(i));
    b.append(element("span", two(i + 1), "case-id"), element("span", c.title[lang]));
    $("caseList").append(b);
    $("choose").add(new Option(two(i + 1) + " · " + c.title[lang], i));
  });
  $("group").replaceChildren();
  for (const [k, v] of Object.entries({
    all: "all",
    current: "current",
    standard: "onlyCore",
    boundary: "onlyEdge",
  })) {
    $("group").add(new Option(tr(v), k));
  }
  $("group").value = group;
  for (const key of ["prev", "next", "seek"]) {
    $(key).setAttribute("aria-label", tr(key));
    $(key).title = tr(key);
  }
  $("durations").setAttribute("aria-label", tr("radio"));
  $("durations").replaceChildren(
    ...Object.keys(current().runs).map((g) =>
      button(g + pick("s", " 秒"), "", () => changeGrace(+g))
    )
  );
  buildCase();
}
function buildCase() {
  $("choose").value = selected;
  document.querySelectorAll(".case-btn").forEach((n, i) => {
    if (i === selected) n.setAttribute("aria-current", "true");
    else n.removeAttribute("aria-current");
  });
  $("caseName").textContent = current().title[lang];
  $("number").textContent = two(selected + 1) + " / " + two(data.cases.length);
  $("lesson").textContent = current().lesson[lang];
  $("seek").max = run().rows.length - 1;
  Array.from($("durations").children).forEach((b, i) =>
    b.setAttribute("aria-pressed", String(+Object.keys(current().runs)[i] === grace))
  );
  const rail = $("timeline");
  rail.replaceChildren();
  const rows = run().rows;
  rail.style.gridTemplateColumns = `minmax(75px, 19%) repeat(${rows.length},minmax(0,1fr))`;
  for (const p of ["line", ...names]) {
    const ours = p === "relay",
      heading = p === "line";
    rail.append(element("span", tr(p), heading ? "axis" : "axis label" + (ours ? " ours" : "")));
    rows.forEach((row, i) => {
      const label =
        tr(p) +
        " · " +
        row.t +
        "s" +
        (heading
          ? ""
          : row.signals[p]
            ? pick(" · alert", " · 提醒")
            : pick(" · no alert", " · 无提醒"));
      const b = button(
        heading ? row.t : null,
        "slot" + (heading ? " head" : "") + (ours ? " ours last" : ""),
        () => go(i),
        label
      );
      if (!heading && row.signals[p]) b.append(element("span"));
      b.dataset.step = i;
      rail.append(b);
    });
  }
  paint();
  scores();
}
function changeGrace(value) {
  stop();
  grace = value;
  buildCase();
}
function select(i) {
  stop();
  selected = i;
  index = current().focus;
  $("packet").parentNode.open = false;
  buildCase();
}
function go(i) {
  stop();
  index = Math.min(run().rows.length - 1, Math.max(0, i));
  paint();
}
function stop() {
  clearInterval(timer);
  timer = 0;
  transport();
}
function transport() {
  const last = index === run().rows.length - 1;
  $("playLabel").textContent = tr(timer ? "pause" : last ? "replay" : "play");
  $("playIcon").textContent = timer ? "Ⅱ" : last ? "↻" : "▶";
  $("prev").disabled = index === 0;
  $("next").disabled = last;
}
function play() {
  if (timer) return stop();
  if (index === run().rows.length - 1) index = 0;
  timer = setInterval(() => {
    index++;
    if (index >= run().rows.length - 1) stop();
    paint();
  }, 1450);
  paint();
}
function svg(tag, attrs, parent, text) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (text !== undefined) el.textContent = text;
  parent.append(el);
  return el;
}
function draw(row, packet) {
  const layer = $("tracks");
  layer.replaceChildren();
  $("scene").setAttribute(
    "aria-label",
    tr("synthetic") + " · " + tr(row.state) + " · " + $("incoming").textContent
  );
  const tracks = [...row.tracks];
  if (row.op === "exit" && row.reason === "exited") {
    tracks.push({ x: packet.payload.after.box[0], id: row.id, departed: true });
  }
  if (row.reason === "rejoined" && index && row.op === "new") {
    const old = run().rows[index - 1].tracks.find((t) => t.until);
    if (old) {
      svg(
        "rect",
        {
          x: old.x - 4,
          y: 88,
          width: 78,
          height: 144,
          rx: 5,
          stroke: "#ffcd78",
          "stroke-width": 2,
          "stroke-dasharray": "5 4",
          fill: "none",
        },
        layer
      );
      svg(
        "text",
        { x: old.x - 12, y: 112, fill: "#ffcd78", "font-size": 18, "text-anchor": "end" },
        layer,
        old.id
      );
    }
  }
  for (const t of tracks) {
    if (t.x === null) {
      svg("text", { x: 380, y: 159, fill: "#ffe19f", "font-size": 18 }, layer, t.id + " · ?");
      svg("text", { x: 380, y: 187, fill: "#ffe19f", "font-size": 15 }, layer, tr("missing"));
      continue;
    }
    const held = !!t.until;
    const color = held ? "#f5c66d" : t.departed ? "#b3cad3" : "#84f3d8";
    const g = svg("g", { transform: `translate(${t.x},94)` }, layer);
    svg(
      "rect",
      {
        width: 78,
        height: 144,
        rx: 5,
        fill: color,
        "fill-opacity": held ? ".025" : ".08",
        stroke: color,
        "stroke-width": 2.2,
        "stroke-dasharray": held ? "6 5" : "none",
      },
      g
    );
    svg("rect", { y: -25, width: 34, height: 25, rx: 4, fill: color }, g);
    svg(
      "text",
      {
        x: 17,
        y: -7,
        "font-size": 17,
        "font-weight": "bold",
        fill: "#112d36",
        "text-anchor": "middle",
      },
      g,
      t.id
    );
    const person = svg("g", { opacity: held ? ".35" : ".96" }, g);
    svg("ellipse", { cx: 39, cy: 134, rx: 30, ry: 6, fill: "#061c23", opacity: ".52" }, person);
    svg("circle", { cx: 39, cy: 23, r: 13, fill: color }, person);
    svg(
      "path",
      {
        d: "M18 78 23 50Q25 45 39 45T55 50L60 78",
        fill: "none",
        stroke: color,
        "stroke-linecap": "round",
        "stroke-width": 10,
      },
      person
    );
    svg(
      "path",
      {
        d: "M39 50V79M34 79L29 127M44 79L49 127",
        stroke: color,
        "stroke-linecap": "round",
        "stroke-width": 14,
      },
      person
    );
    svg("rect", { x: 27, y: 43, width: 24, height: 43, rx: 8, fill: color }, person);
    if (held)
      svg("text", { x: 88, y: 41, fill: color, "font-size": 17 }, g, "+" + (t.until - row.t) + "s");
  }
  if (!tracks.length) {
    const key =
      row.state === "unavailable" ? "lost" : row.state === "unknown" ? "waiting" : "blank";
    svg(
      "text",
      { x: 320, y: 181, "text-anchor": "middle", fill: "#d3f7ef", "font-size": 21 },
      layer,
      tr(key)
    );
  }
}
function paint() {
  const rows = run().rows,
    row = rows[index],
    packet = current().packets[index];
  const [title, detail] = explanations[row.reason] || [
    [row.reason, row.reason],
    ["", ""],
  ];
  $("seek").value = index;
  $("seek").setAttribute("aria-valuetext", row.t + "s · " + tr(row.state));
  $("counter").textContent = index + 1 + " / " + rows.length;
  $("timestamp").textContent = "T + " + two(row.t) + " s";
  $("incoming").textContent =
    tr(row.op === "offline" ? "offlineOp" : row.op) + (row.id ? " · " + row.id : "");
  $("state").textContent = tr(row.state);
  $("state").className = "state " + row.state;
  $("count").textContent =
    pick("Tracks · ", "轨迹数 · ") +
    (row.state === "unknown" || row.state === "unavailable" ? "—" : row.count);
  $("action").textContent = title[lang];
  $("action").className = row.signals.relay ? "alert" : "";
  $("explain").textContent = detail[lang];
  $("reason").textContent = row.reason;
  if (row.op === "end" && grace === 0 && row.reason === "exited") {
    $("action").textContent = pick("Hold disabled", "已关闭保留");
    $("explain").textContent = pick(
      "An in-zone end clears this track immediately.",
      "跟踪结束后立刻清除这条轨迹。"
    );
  }
  const before = rows.slice(0, index);
  const alerted = before.some((r) => r.visit === row.visit && r.signals.relay);
  if (row.signals.relay && alerted) {
    $("action").textContent = pick("One extra alert", "多提醒了一次");
    $("action").className = "issue";
  } else if (row.reason === "rejoined" && row.op === "new" && row.visit && !alerted) {
    $("action").textContent = pick("Missed an entry", "漏掉一次进入");
    $("action").className = "issue";
  }
  $("packetKind").textContent = packet.kind === "events" ? "frigate/events" : packet.kind;
  $("packet").textContent = JSON.stringify(packet, null, 2);
  document.querySelectorAll(".slot").forEach((b) => {
    const active = Number(b.dataset.step) === index;
    b.classList.toggle("selected", active);
    b.tabIndex = b.classList.contains("head") ? 0 : -1;
  });
  draw(row, packet);
  transport();
}
function scores() {
  const single = group === "current";
  const result = single ? run() : data.summary[group][grace],
    relay = result.scores.relay;
  const n = single ? 1 : result.cases;
  $("compareNote").textContent = pick(
    `${n} scenario${n === 1 ? "" : "s"} · ${relay.visits} scripted entries · ${grace}s hold. Zone Relay sent ${relay.alerts} alert${relay.alerts === 1 ? "" : "s"}.`,
    `${n} 个场景，共标注 ${relay.visits} 次进入。保留 ${grace} 秒时，Zone Relay 共提醒 ${relay.alerts} 次。`
  );
  $("scores").replaceChildren();
  for (const p of names) {
    const s = result.scores[p],
      row = element("tr");
    const h = element("th", tr(p));
    h.scope = "row";
    row.append(h);
    row.append(element("td", s.hits + " / " + s.visits));
    for (const k of ["duplicate", "missed", "unmatched"])
      row.append(element("td", s[k], s[k] ? "flag" : ""));
    $("scores").append(row);
  }
  const gapCount = single ? result.rows.filter((r) => r.gap).length : result.gap_samples;
  const errors = single
    ? result.rows.filter((r) => r.gap && r.state === "clear").length
    : result.false_clear;
  const gaps = gapCount
    ? pick(
        `Zone Relay showed clear on ${errors} of ${gapCount} gap samples. `,
        `证据缺失时误判无人 ${errors} / ${gapCount} 次。`
      )
    : "";
  $("condition").textContent =
    gaps +
    pick(
      "The 200 ms input delay is scripted. No real device latency was measured.",
      "首次提醒的 200 毫秒来自脚本设定，未测量实际设备延迟。"
    );
}
$("play").onclick = play;
$("next").onclick = () => go(index + 1);
$("prev").onclick = () => go(index - 1);
$("seek").oninput = (e) => go(+e.target.value);
$("reset").onclick = () => changeGrace(data.grace);
$("choose").onchange = (e) => select(+e.target.value);
$("lang").onclick = () => {
  stop();
  lang = 1 - lang;
  buildLabels();
};
$("group").onchange = (e) => {
  group = e.target.value;
  scores();
};
document.addEventListener("visibilitychange", () => {
  if (document.hidden) stop();
});
document.addEventListener("keydown", (e) => {
  if (
    e.altKey ||
    e.ctrlKey ||
    e.metaKey ||
    ["SELECT", "INPUT", "TEXTAREA"].includes(e.target.tagName)
  )
    return;
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    e.preventDefault();
    go(index + (e.key === "ArrowRight" ? 1 : -1));
  }
});
buildLabels();
