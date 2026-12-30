"use strict";
// Text here may have been written by strangers, so it is only ever set as text, never as HTML.
const $ = (id) => document.getElementById(id);
const make = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const icon = (name) => {
  const svg = document.createElementNS(SVG, "svg"), use = document.createElementNS(SVG, "use");
  use.setAttribute("href", `#${name}`);
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
};
const SVG = "http://www.w3.org/2000/svg";
const word = (n, one, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const local = (when, options) => new Date(when * 1000).toLocaleDateString(undefined, options);
const PAGES = ["home", "reels", "skills", "replies"];

let data = null, snapshot = "", page = "home", topic = null, picked = null;
let month = null;  // months since year 0, so stepping is adding one
let leaving = null;  // a reply being discarded, until it is too late to undo
const shown = {};  // the numbers on screen, so the next ones can count from them
const thisMonth = () => new Date().getFullYear() * 12 + new Date().getMonth();
const monthOf = (when) => { const d = new Date(when * 1000); return d.getFullYear() * 12 + d.getMonth(); };
const dayOf = (when) => new Date(when * 1000).getDate();
const monthName = (m, options) => new Date(Math.floor(m / 12), m % 12, 1).toLocaleDateString(undefined, options);
const length = (m) => new Date(Math.floor(m / 12), m % 12 + 1, 0).getDate();
const reels = () => data.reels.map((r) => ({ ...r, when: r.watched_at }));
const skills = () => data.reels.flatMap((r) => r.lessons.map((l) => ({ ...l, reel: r, when: l.created_at })));
const drafts = () => data.replies.filter((r) => r.status === "draft" && r.id !== leaving?.id);
const within = (items, m = month) => items.filter((x) => monthOf(x.when) === m);
const perDay = (items) => items.reduce((days, x) => { days[dayOf(x.when)]++; return days; }, Array(32).fill(0));

async function ask(path, body) {
  const closed = new Error("The dashboard has closed. Ask Claude to open it again.");
  const options = body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const answer = await fetch(path, options).catch(() => { throw closed; });
  if (answer.status === 403) throw closed;
  const result = await answer.json();
  if (!answer.ok) throw new Error(result.error);
  return result;
}

function play(reel, at, text) {
  const video = document.querySelector("#player video");
  $("said").textContent = text;
  video.src = `/video/${reel.id}`;
  video.addEventListener("loadedmetadata", () => {
    video.currentTime = Math.max(0, at - 0.5);
    video.play().catch(() => {});
  }, { once: true });
  $("player").showModal();
}

function item(name, main, small, side, action) {
  const words = make("div", {}, make("b", { textContent: main }));
  if (small) words.append(make("small", { textContent: small }));
  const row = make(action ? "button" : "div", { className: "item" }, make("i", {}, icon(name)), words, make("span", { textContent: side }));
  if (action) row.addEventListener("click", action);
  return row;
}

function reelItem(reel) {
  return item(reel.playable ? "play" : "clapperboard", reel.author || reel.name || reel.id, reel.summary, word(reel.lessons.length, "skill"),
    reel.playable && (() => play(reel, 0, reel.summary || "")));
}

function skillItem(skill) {
  const from = skill.reel.author || skill.reel.name || skill.reel.id;
  return item(skill.reel.playable ? "play" : "lightbulb", skill.lesson, from, clock(skill.at),
    skill.reel.playable && (() => play(skill.reel, skill.at, skill.lesson)));
}

function replyItem(reply) {
  if (reply.status === "sending") return unconfirmed(reply);
  if (reply.status !== "draft") {
    const state = { sent: "Sent", discarded: "Discarded" }[reply.status];
    return item(reply.status === "sent" ? "check" : "message-circle", reply.draft, `To @${reply.username}: ${reply.comment}`, state);
  }
  const text = make("textarea", { value: reply.draft, maxLength: 1000, id: `draft-${reply.id}` });
  text.dataset.from = reply.draft;
  const send = make("button", { className: "strong", textContent: "Send reply", disabled: !data.connected });
  const discard = make("button", { className: "quiet", textContent: "Discard" });
  const note = make("p", { textContent: data.connected ? "" : "Connect Instagram to send." });
  note.setAttribute("role", "status");
  send.addEventListener("click", async () => {
    text.disabled = send.disabled = discard.disabled = true;
    try {
      await ask(`/api/replies/${reply.id}/send`, { text: text.value });
      await load();
      toast(`Reply sent to @${reply.username}`);
    } catch (error) {
      await load();  // it is a draft again, or it needs the person to look at the post
      toast(error.message);
      text.disabled = discard.disabled = false;
      send.disabled = !data.connected;
    }
  });
  text.addEventListener("input", () => { send.disabled = !data.connected || !text.value.trim(); });
  discard.addEventListener("click", () => discardSoon(reply.id));
  return make("div", { className: "reply" }, make("b", { textContent: `@${reply.username}: ` }), reply.comment,
    make("label", { textContent: "Your reply", htmlFor: text.id }), text, make("div", { className: "do" }, send, discard, note));
}

// Instagram's answer was lost, so only the person can tell whether the reply is there.
function unconfirmed(reply) {
  const there = make("button", { className: "strong", textContent: "It was sent" });
  const missing = make("button", { className: "quiet", textContent: "It is not there" });
  const answer = (button, what) => button.addEventListener("click", async () => {
    there.disabled = missing.disabled = true;
    try {
      await ask(`/api/replies/${reply.id}/${what}`, {});
      await load();
    } catch (error) {
      toast(error.message);
    }
    there.disabled = missing.disabled = false;
  });
  answer(there, "was-sent");
  answer(missing, "not-sent");
  return make("div", { className: "reply" }, make("b", { textContent: `@${reply.username}: ` }), reply.comment,
    make("p", { textContent: `Your reply: ${reply.draft}` }),
    make("p", { textContent: "Instagram did not confirm this one. Look at the post: is your reply there?" }),
    make("div", { className: "do" }, there, missing));
}

// Discarding waits a few seconds, so it can be undone.
function discardSoon(id) {
  finishDiscard();
  leaving = { id, timer: setTimeout(finishDiscard, 6000) };
  draw();
  toast("Reply discarded", () => { clearTimeout(leaving?.timer); leaving = null; draw(); });
}

async function finishDiscard() {
  if (!leaving) return;
  const { id, timer } = leaving;
  clearTimeout(timer);
  const reply = data.replies.find((r) => r.id === id);
  reply.status = "discarded";
  leaving = null;
  $("toast").classList.remove("on");
  try {
    await ask(`/api/replies/${id}/discard`, {});
  } catch (error) {
    toast(error.message);
  }
  load();
}

let hide;
function toast(text, undo) {
  clearTimeout(hide);
  const button = document.querySelector("#toast button");
  document.querySelector("#toast span").textContent = text;
  button.hidden = !undo;
  button.onclick = () => { $("toast").classList.remove("on"); undo(); };
  $("toast").classList.add("on");
  if (!undo) hide = setTimeout(() => $("toast").classList.remove("on"), 4000);
}

// A big number that counts from what it was to what it is now.
function number(name, value) {
  const node = make("div", { className: "big", textContent: value.toLocaleString() });
  const from = shown[name] ?? 0, start = performance.now();
  shown[name] = value;
  if (from === value || !moving()) return node;
  const step = (now) => {
    const t = Math.min(1, Math.max(0, (now - start) / 500));
    node.textContent = Math.round(from + (value - from) * (1 - (1 - t) ** 4)).toLocaleString();
    if (t < 1 && node.isConnected) requestAnimationFrame(step);
  };
  node.textContent = from.toLocaleString();
  requestAnimationFrame(step);
  return node;
}
const moving = () => document.body.classList.contains("move") && !matchMedia("(prefers-reduced-motion: reduce)").matches;
const tile = (value, name) => make("div", {}, make("b", { textContent: value }), make("span", { textContent: name }));
const card = (title, link, ...inside) => {
  const head = make("div", { className: "head" }, make("h2", { textContent: title }));
  if (link) head.append(make("a", { href: link, textContent: "See all" }));
  return make("section", { className: "card" }, head, ...inside);
};
const empty = (text) => make("p", { className: "empty", textContent: text });
const howToStart = () => (data.waiting ? "Ask Claude: “Watch my new reels.”" : `Put videos in ${data.folder}, then ask Claude: “Watch my new reels.”`);
const howToReply = () => (data.connected ? "Ask Claude: “Draft replies to my new comments.”" : "To answer comments, connect Instagram: run insta-saver connect in a terminal.");

function compare(now, before) {
  const name = monthName(month - 1, { month: "long" });
  if (!before) return "";
  return now === before ? `Same as all of ${name}` : `${Math.abs(now - before).toLocaleString()} ${now > before ? "more" : "fewer"} than all of ${name}`;
}

function watchedCard() {
  const list = within(reels()), counts = perDay(list), today = month === thisMonth() ? new Date().getDate() : 32;
  let run = 0, best = 0;
  for (let d = 1; d <= length(month); d++) best = Math.max(best, run = counts[d] ? run + 1 : 0);
  const grid = make("div", { className: "days" });
  // 1 January 2024 was a Monday.
  for (let i = 1; i <= 7; i++) grid.append(make("span", { textContent: new Date(2024, 0, i).toLocaleDateString(undefined, { weekday: "short" }).slice(0, 2) }));
  const blank = (new Date(Math.floor(month / 12), month % 12, 1).getDay() + 6) % 7;
  for (let d = 1; d <= length(month); d++) {
    const date = make("button", { className: "date", textContent: d, disabled: !counts[d] });
    if (counts[d]) date.replaceChildren(icon("check"));
    date.classList.toggle("done", counts[d] > 0);
    date.classList.toggle("none", !counts[d] && d < today);
    date.classList.toggle("today", d === today && !counts[d]);
    if (d === 1) date.style.gridColumnStart = blank + 1;
    date.style.setProperty("--i", d);
    const name = new Date(Math.floor(month / 12), month % 12, d).toLocaleDateString(undefined, { day: "numeric", month: "long" });
    date.title = `${name}: ${word(counts[d], "reel")}`;
    date.setAttribute("aria-label", date.title);
    date.addEventListener("click", () => { picked = d; location.hash = "reels"; });
    grid.append(date);
  }
  const left = make("div", { className: "left" }, make("div", { className: "head" }, make("h2", { textContent: "Reels watched" })), number("reels", list.length),
    make("p", { className: "under", textContent: compare(list.length, within(reels(), month - 1).length) || (list.length ? "" : howToStart()) }),
    make("div", { className: "tiles" }, tile(word(counts.filter(Boolean).length, "day"), "With a reel watched"), tile(word(best, "day"), "Best run")));
  return make("section", { className: "card watched" }, left, grid);
}

function skillsCard() {
  const list = within(skills()), watched = within(reels()).length;
  const box = make("div", { className: "line" });
  const last = within(skills(), month - 1);
  const key = make("div", { className: "key" }, make("span", { textContent: monthName(month, { month: "long" }) }));
  if (last.length) key.append(make("span", { textContent: monthName(month - 1, { month: "long" }) }));
  const node = card("Skills learnt", "#skills", number("skills", list.length),
    make("p", { className: "under", textContent: watched ? `About ${(list.length / watched).toLocaleString(undefined, { maximumFractionDigits: 1 })} from each reel` : "" }), box, key);
  box.draw = () => drawLine(box, list, last);
  return node;
}

// The running total, day by day, over the month before.
function drawLine(box, list, last) {
  const w = box.clientWidth, h = box.clientHeight, left = 40, floor = h - 26, days = length(month);
  const until = month === thisMonth() ? new Date().getDate() : days;
  const sum = (items) => { let total = 0; return perDay(items).map((n) => (total += n)); };
  const now = sum(list), before = sum(last), top = Math.max(now[until], before[31], 4);
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 1e4, 1e5].find((s) => s * 4 >= top) || top / 4;
  const high = step * Math.ceil(top / step);
  const x = (d) => left + (d - 1) / (days - 1) * (w - left - 8), y = (n) => floor - n / high * (floor - 10);
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `${word(now[until], "skill")} by ${monthName(month, { month: "long" })} ${until}`);
  const add = (tag, values, text) => {
    const node = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(values)) node.setAttribute(k, v);
    if (text !== undefined) node.textContent = text;
    svg.append(node);
    return node;
  };
  for (let n = 0; n <= high; n += step) {
    add("line", { class: "rule", x1: left, x2: w, y1: y(n), y2: y(n) });
    add("text", { x: left - 10, y: y(n) + 4, "text-anchor": "end" }, n.toLocaleString());
  }
  for (const d of [1, 8, 15, 22, days]) add("text", { x: x(d), y: h - 4, "text-anchor": d === 1 ? "start" : d === days ? "end" : "middle" }, d);
  const path = (sums, end) => Array.from({ length: end }, (_, i) => `${i ? "L" : "M"}${x(i + 1).toFixed(1)} ${y(sums[i + 1]).toFixed(1)}`).join("");
  if (last.length) add("path", { class: "last", d: path(before, Math.min(days, length(month - 1))) });
  add("path", { class: "area", d: `${path(now, until)}L${x(until)} ${floor}L${left} ${floor}Z` });
  add("path", { class: "now", pathLength: 1, d: path(now, until) });
  const dot = add("circle", { class: "dot", r: 5, cx: x(until), cy: y(now[until]) });
  const tip = make("div", { className: "tip" });
  box.replaceChildren(svg, tip);
  box.onpointermove = (event) => {
    const d = Math.min(until, Math.max(1, Math.round((event.clientX - box.getBoundingClientRect().left - left) / (w - left - 8) * (days - 1)) + 1));
    dot.setAttribute("cx", x(d));
    dot.setAttribute("cy", y(now[d]));
    tip.textContent = `${d} ${monthName(month, { month: "short" })}: ${word(now[d] - now[d - 1], "new skill")}, ${now[d].toLocaleString()} so far`;
    tip.style.transform = `translate(${Math.min(w - tip.offsetWidth, Math.max(0, x(d) - tip.offsetWidth / 2))}px, ${Math.max(-8, y(now[d]) - 52)}px)`;
    tip.style.opacity = 1;
  };
  box.onpointerleave = () => {
    tip.style.opacity = 0;
    dot.setAttribute("cx", x(until));
    dot.setAttribute("cy", y(now[until]));
  };
}

function topics(items) {
  const counts = new Map();
  for (const { topic: name } of items) counts.set(name, (counts.get(name) || 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1]);
}

function topicsCard() {
  const all = topics(within(skills()));
  const rows = all.slice(0, 5).map(([name, n]) => {
    const row = make("button", { className: "topic" }, make("span", { textContent: name }), make("b", { textContent: n.toLocaleString() }), make("i"));
    row.style.setProperty("--share", `${n / all[0][1] * 100}%`);
    row.addEventListener("click", () => { topic = name; location.hash = "skills"; });
    return row;
  });
  return card("Skills by topic", null, make("div", { className: "stack" }, ...(rows.length ? rows : [empty(howToStart())])));
}

function newestCard() {
  const newest = within(skills()).sort((a, b) => b.when - a.when).slice(0, 4);
  return card("Newest skills", "#skills", make("div", { className: "stack" }, ...(newest.length ? newest.map(skillItem) : [empty(howToStart())])));
}

function repliesCard() {
  const waiting = drafts(), written = within(data.replies.map((r) => ({ ...r, when: r.created_at })));
  const sent = within(data.replies.filter((r) => r.status === "sent").map((r) => ({ ...r, when: r.handled_at })));
  const inside = waiting.length ? replyItem(waiting[0]) : empty(written.length ? "Nothing is waiting for you." : howToReply());
  return card(waiting.length ? `${word(waiting.length, "reply", "replies")} waiting for you` : "Replies", data.replies.length && "#replies", make("div", { className: "stack" }, inside),
    make("div", { className: "tiles" }, tile(written.length.toLocaleString(), "Written"), tile(sent.length.toLocaleString(), "Sent")));
}

function listPage(items, show, how) {
  const list = make("div", { className: "card list" });
  if (!items.length) list.append(empty(how));
  const more = (from) => {
    list.append(...items.slice(from, from + 60).map(show));
    if (items.length <= from + 60) return;
    const button = make("button", { className: "quiet", textContent: "Show more" });
    button.addEventListener("click", () => { button.remove(); more(from + 60); });
    list.append(button);
  };
  more(0);
  return list;
}

function filters(names, chosen, choose) {
  const row = make("div", { className: "filters", ariaLabel: "Show", role: "group" });
  for (const name of names) {
    const button = make("button", { textContent: name ?? "All" });
    button.setAttribute("aria-pressed", name === chosen);
    button.addEventListener("click", () => { choose(name); draw(); });
    row.append(button);
  }
  return row;
}

const newestFirst = (a, b) => b.when - a.when;
const VIEWS = {
  home() {
    return ["Home", data.waiting ? `${word(data.waiting, "new reel")} to watch. Ask Claude: “Watch my new reels.”` : "What Claude watched, learnt and wrote for you.",
      make("div", { className: "home" }, watchedCard(), skillsCard(), topicsCard(), repliesCard(), newestCard())];
  },
  reels() {
    const all = within(reels()), list = all.filter((r) => !picked || dayOf(r.when) === picked).sort(newestFirst);
    const name = picked && local(list[0]?.when ?? 0, { weekday: "long", day: "numeric", month: "long" });
    return ["Reels", `${word(list.length, "reel")} watched`, picked && list.length ? filters([null, name], name, () => { picked = null; }) : "", listPage(list, reelItem, howToStart())];
  },
  skills() {
    const all = within(skills()), names = topics(all).map(([name]) => name);
    const chosen = names.includes(topic) ? topic : null;
    const list = all.filter((s) => !chosen || s.topic === chosen).sort((a, b) => newestFirst(a, b) || a.at - b.at);
    return ["Skills", `${word(list.length, "skill")} learnt`, names.length > 1 ? filters([null, ...names], chosen, (name) => { topic = name; }) : "", listPage(list, skillItem, howToStart())];
  },
  replies() {
    const done = within(data.replies.filter((r) => r.status !== "draft" && r.status !== "sending").map((r) => ({ ...r, when: r.handled_at || r.created_at }))).sort(newestFirst);
    const waiting = drafts(), unsure = data.replies.filter((r) => r.status === "sending");
    return ["Replies", waiting.length ? `${waiting.length.toLocaleString()} waiting for you. Nothing is sent until you press Send.` : "Nothing is waiting for you.", listPage([...unsure, ...waiting, ...done], replyItem, howToReply())];
  },
};

function draw() {
  const edited = [...document.querySelectorAll("textarea")].filter((t) => t.value !== t.dataset.from).map((t) => [t.id, t.value]);
  const first = Math.min(...[...reels(), ...skills()].map((x) => monthOf(x.when)), ...data.replies.map((r) => monthOf(r.created_at)), thisMonth());
  if (month === null) month = data.reels.length ? Math.max(...data.reels.map((r) => monthOf(r.watched_at))) : thisMonth();
  const [title, about, ...inside] = VIEWS[page]();
  document.querySelector("h1").textContent = title;
  $("about").textContent = about;
  $("view").replaceChildren(...inside);
  for (const box of document.querySelectorAll(".line")) box.draw();
  document.querySelector("#month span").textContent = monthName(month, { month: "long", year: "numeric" });
  $("before").disabled = month <= first;
  $("after").disabled = month >= thisMonth();
  $("sample").hidden = !data.sample;
  document.querySelector("nav").style.setProperty("--at", PAGES.indexOf(page));
  document.querySelectorAll("nav a").forEach((a, i) => (PAGES[i] === page ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  const [toWatch, toSend] = document.querySelectorAll("nav b");
  toWatch.textContent = data.waiting || "";
  toSend.textContent = drafts().length || "";
  for (const [id, value] of edited) if ($(id)) $(id).value = value;  // keep an edit in progress
}

async function load() {
  try {
    const next = await ask("/api/library");
    $("problem").hidden = true;
    const text = JSON.stringify(next);
    if (text === snapshot) return;
    snapshot = text;
    data = next;
    draw();
  } catch (error) {
    $("problem").textContent = error.message;
    $("problem").hidden = false;
  }
}

function go() {
  const next = location.hash.slice(1);
  page = PAGES.includes(next) ? next : "home";
  if (page !== "reels") picked = null;
  if (page !== "skills") topic = null;
  if (!data) return;
  draw();
  scrollTo(0, 0);
}

function stepMonth(by) {
  month += by;
  picked = null;
  draw();
}

function setTheme(name) {
  document.documentElement.dataset.theme = name;
  const next = name === "dark" ? "light" : "dark";
  document.querySelector("#theme use").setAttribute("href", next === "dark" ? "#moon" : "#sun");
  $("theme").setAttribute("aria-label", `Use ${next} colours`);
}

setTheme(matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
$("theme").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
$("before").addEventListener("click", () => stepMonth(-1));
$("after").addEventListener("click", () => stepMonth(1));
document.body.classList.add("move");
addEventListener("pointerdown", () => document.body.classList.add("move"), true);
addEventListener("keydown", () => document.body.classList.remove("move"), true);
addEventListener("hashchange", go);
addEventListener("resize", () => {
  document.body.classList.remove("move");
  for (const box of document.querySelectorAll(".line")) box.draw();
});
addEventListener("pagehide", () => {  // leaving the page keeps the choice to discard
  if (leaving) fetch(`/api/replies/${leaving.id}/discard`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}", keepalive: true });
});
$("close").addEventListener("click", () => $("player").close());
$("player").addEventListener("click", (event) => { if (event.target === $("player")) $("player").close(); });
$("player").addEventListener("close", () => { const v = document.querySelector("#player video"); v.pause(); v.removeAttribute("src"); v.load(); });
addEventListener("focus", load);  // Claude may have done something while this was in the background
go();
load();
