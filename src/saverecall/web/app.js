"use strict";
// Everything shown here may have been written by strangers, so text is only ever set as text, never as HTML.
const $ = (id) => document.getElementById(id);
const make = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c !== null));
  return node;
};
const draw = (tag, attributes, ...children) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attributes)) node.setAttribute(k, v);
  node.append(...children);
  return node;
};
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const day = (ms) => new Date(ms).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const count = (n, one, many = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : many}`;

const PAGE = 20, TOPICS = 10;
const phone = matchMedia("(max-width: 800px)");
let data = null, snapshot = "", topic = null, found = null, shown = PAGE, allTopics = false, postsLoaded = false;

async function ask(path, body) {
  const options = body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let answer;
  try {
    answer = await fetch(path, options);
  } catch {
    throw new Error("The dashboard has closed. Ask Claude to open it again.");
  }
  if (answer.status === 403) throw new Error("The dashboard has closed. Ask Claude to open it again.");
  const result = await answer.json();
  if (!answer.ok) throw new Error(result.error);
  return result;
}

function problem(error) {
  $("problem").textContent = error ? error.message : "";
  $("problem").hidden = !error;
}

function empty(title, ...lines) {
  return make("div", { className: "empty" }, make("h2", { textContent: title }), ...lines.map((t) => make("p", { textContent: t })));
}

function play(reel, lesson) {
  const video = document.querySelector("#player video");
  $("said").textContent = lesson.lesson;
  $("proof").textContent = `${clock(lesson.at)}  ${lesson.evidence}`;
  video.src = `/video/${reel.id}`;
  video.addEventListener("loadedmetadata", () => {
    video.currentTime = Math.max(0, lesson.at - 0.5);
    video.play().catch(() => {});
  }, { once: true });
  $("player").showModal();
}

function film(reel) {
  const strip = make("div", { className: "film" });
  strip.append(make("div", { className: "edge" }, make("span", { textContent: "0:00" }), make("span", { textContent: clock(reel.seconds) })));
  const missing = () => make("p", { className: "gone", textContent: "The video has been moved or deleted. Its lessons are kept." });
  if (!reel.playable) {
    strip.append(missing());
    return strip;
  }
  const image = make("img", { loading: "lazy", alt: "Frames from this reel, in order", src: `/strip/${reel.id}` });
  image.addEventListener("error", () => image.replaceWith(missing()));
  strip.append(image);
  // Each mark is its own small drawing placed by percentage, so the pencil keeps its shape at any width.
  const marks = draw("svg", { class: "marks", "aria-hidden": "true" });
  for (const lesson of reel.lessons) {
    const x = Math.min(99.4, Math.max(0.6, (lesson.at / reel.seconds) * 100));
    marks.append(draw("svg", { x: `${x}%`, y: "100%", overflow: "visible" },
      draw("g", { "data-lesson": lesson.id },
        draw("path", { d: "M-1.5 15 C-.5 9 .5 3 0 -9" }),
        draw("path", { class: "ring", d: "M9 -92 C-22 -100 -37 -74 -36 -48 C-35 -18 -18 -4 3 -5 C26 -6 38 -28 36 -54 C34 -80 18 -95 -8 -90" }))));
  }
  strip.append(marks);
  return strip;
}

function reelBlock(reel, lessons) {
  const block = make("article", { className: "reel" });
  const top = make("header", {}, make("h2", { textContent: reel.author || reel.name || reel.id }));
  if (/^https:\/\/www\.instagram\.com\//.test(reel.url || "")) {
    top.append(make("a", { href: reel.url, target: "_blank", rel: "noreferrer", textContent: "Open on Instagram" }));
  }
  const list = make("ul");
  block.append(top, film(reel));
  if (reel.summary) block.append(make("p", { className: "summary", textContent: reel.summary }));
  if (!reel.lessons.length) block.append(make("p", { className: "quiet summary", textContent: "Watched, but no lessons were saved from it." }));
  for (const lesson of lessons) {
    const row = make("button", { className: "lesson", disabled: !reel.playable },
      make("time", { textContent: clock(lesson.at) }),
      make("span", {}, make("b", { textContent: lesson.lesson }), make("i", { textContent: lesson.evidence })),
      make("em", { textContent: lesson.topic }));
    const mark = (on) => () => block.querySelector(`[data-lesson="${lesson.id}"]`)?.classList.toggle("on", on);
    row.addEventListener("pointerenter", mark(true));
    row.addEventListener("pointerleave", mark(false));
    row.addEventListener("focus", mark(true));
    row.addEventListener("blur", mark(false));
    row.addEventListener("click", () => play(reel, lesson));
    list.append(make("li", {}, row));
  }
  block.append(list);
  return block;
}

function drawTopics() {
  const most = Math.max(1, ...data.topics.map((t) => t.lessons));
  const limit = phone.matches ? 4 : TOPICS;
  const list = allTopics ? data.topics : data.topics.filter((t, i) => i < limit || t.topic === topic);
  $("topics").replaceChildren(...list.map((t) => {
    const bar = draw("svg", { preserveAspectRatio: "none", viewBox: "0 0 100 6", "aria-hidden": "true" },
      draw("rect", { width: (t.lessons / most) * 100, height: 6 }));
    const button = make("button", { className: "topic", title: `${count(t.lessons, "lesson")} from ${count(t.reels, "reel")}` },
      make("b", { textContent: t.topic }), make("span", { textContent: t.lessons }), bar);
    button.setAttribute("aria-pressed", t.topic === topic);
    button.addEventListener("click", () => { topic = topic === t.topic ? null : t.topic; shown = PAGE; drawLessons(); });
    return make("li", {}, button);
  }));
  $("more-topics").hidden = data.topics.length <= limit;
  $("more-topics").textContent = allTopics ? "Show fewer topics" : `Show all ${data.topics.length} topics`;
  document.querySelector("aside").hidden = !data.topics.length;
}

function drawLessons() {
  drawTopics();
  const filtering = topic !== null || found !== null;
  const rank = found && new Map(found.map((id, i) => [id, i]));
  let list = data.reels.map((reel) => ({
    reel, lessons: reel.lessons.filter((l) => (topic === null || l.topic === topic) && (!rank || rank.has(l.id))),
  }));
  if (filtering) list = list.filter((x) => x.lessons.length);
  if (rank) {
    const best = (x) => Math.min(...x.lessons.map((l) => rank.get(l.id)));
    list.sort((a, b) => best(a) - best(b));
  }
  const waiting = data.waiting ? `${count(data.waiting, "video")} in ${data.folder} not watched yet. Ask Claude: “Watch my new reels.”` : "";
  if (!data.reels.length) {
    $("status").textContent = "";
    $("reels").replaceChildren(empty("No reels watched yet",
      waiting || `Put a few videos in ${data.folder}, then ask Claude: “Watch my new reels.”`,
      "Each one appears here as a strip of film, marked where its lessons came from."));
  } else if (!list.length) {
    $("status").textContent = "";
    $("reels").replaceChildren(empty("Nothing found", "Try another word. Search looks for words, not meaning."));
  } else {
    const lessons = list.reduce((n, x) => n + x.lessons.length, 0);
    $("status").textContent = `${count(lessons, "lesson")} from ${count(list.length, "reel")}. ${filtering ? "" : waiting}`;
    $("reels").replaceChildren(...list.slice(0, shown).map((x) => reelBlock(x.reel, x.lessons)));
  }
  $("more-reels").hidden = list.length <= shown;
}

function drawReplies() {
  $("reply-count").textContent = data.drafts.length ? `(${data.drafts.length})` : "";
  const parts = [];
  if (data.unconfirmed.length) {
    parts.push(make("p", { className: "summary", textContent:
      `Instagram did not confirm ${count(data.unconfirmed.length, "reply", "replies")}, to ${data.unconfirmed.map((r) => "@" + r.username).join(", ")}. Check the post before answering again.` }));
  }
  if (!data.drafts.length) {
    parts.push(data.connected
      ? empty("No replies waiting", "Ask Claude: “Draft replies to my new comments.” They wait here until you send them.")
      : empty("Instagram is not connected", "Run saverecall connect in a terminal. Claude can then draft answers to comments on your own posts, and you send them from here."));
  }
  for (const draft of data.drafts) {
    const text = make("textarea", { value: draft.draft, maxLength: 1000, id: `draft-${draft.id}` });
    const send = make("button", { className: "strong", textContent: "Send reply", disabled: !data.connected });
    const discard = make("button", { className: "link", textContent: "Discard" });
    const note = make("p", { className: "quiet", textContent: data.connected ? "" : "Connect Instagram to send." });
    note.setAttribute("role", "status");
    const card = make("article", { className: "reply" },
      make("h2", { textContent: "@" + draft.username }), make("p", { textContent: draft.comment }),
      make("label", { textContent: "Your reply", htmlFor: text.id }), text, make("div", { className: "do" }, send, discard, note));
    const act = async (what, busy, done) => {
      text.disabled = send.disabled = discard.disabled = true;
      note.textContent = busy;
      try {
        await ask(`/api/replies/${draft.id}/${what}`, { text: text.value });
        data.drafts = data.drafts.filter((d) => d.id !== draft.id);
        $("reply-count").textContent = data.drafts.length ? `(${data.drafts.length})` : "";
        card.querySelector("label").textContent = done;
        card.querySelector(".do").remove();
      } catch (error) {
        note.textContent = error.message;
        text.disabled = discard.disabled = false;
        send.disabled = !data.connected;
      }
    };
    text.addEventListener("input", () => { send.disabled = !data.connected || !text.value.trim(); });
    send.addEventListener("click", () => act("send", "Sending", "Sent"));
    discard.addEventListener("click", () => act("discard", "", "Discarded"));
    parts.push(card);
  }
  $("replies").replaceChildren(...parts);
}

const COLUMNS = [
  ["Views", (n) => n.views], ["Reach", (n) => n.reach], ["Likes", (n) => n.likes], ["Comments", (n) => n.comments],
  ["Saves", (n) => n.saved], ["Shares", (n) => n.shares],
  ["Average watch", (n) => n.ig_reels_avg_watch_time, (v) => `${(v / 1000).toFixed(1)} s`],
];

async function drawPosts() {
  if (!data.connected) {
    $("posts").replaceChildren(empty("Instagram is not connected",
      "Run saverecall connect in a terminal to see how your own posts did, next to what your saved reels taught you."));
    return;
  }
  if (postsLoaded) return;
  $("posts").replaceChildren(make("p", { className: "quiet", textContent: "Asking Instagram for your posts" }));
  try {
    const posts = await ask("/api/posts");
    postsLoaded = true;
    if (!posts.length) { $("posts").replaceChildren(empty("No posts yet", "Your posts appear here with their numbers.")); return; }
    const row = (post) => {
      const title = (post.caption || "No caption").split("\n")[0].slice(0, 90);
      const link = /^https:\/\/www\.instagram\.com\//.test(post.permalink || "");
      return make("tr", {},
        make("td", {}, link ? make("a", { href: post.permalink, target: "_blank", rel: "noreferrer", textContent: title }) : title,
          make("div", { className: "quiet", textContent: post.timestamp ? day(post.timestamp.replace(/\+0000$/, "Z")) : "" })),
        ...COLUMNS.map(([, read, show = (v) => v.toLocaleString()]) => {
          const value = read(post.numbers || {});
          return make("td", { textContent: typeof value === "number" ? show(value) : "–" });
        }));
    };
    $("posts").replaceChildren(make("div", { className: "table" }, make("table", {},
      make("thead", {}, make("tr", {}, make("th", { textContent: "Post" }), ...COLUMNS.map(([name]) => make("th", { textContent: name })))),
      make("tbody", {}, ...posts.map(row)))));
  } catch (error) {
    $("posts").replaceChildren(empty("Your posts could not be loaded", error.message));
  }
}

function page() {
  const here = ["replies", "posts"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "lessons";
  for (const name of ["lessons", "replies", "posts"]) $(name).hidden = name !== here;
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === "#" + here) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");
  }
  scrollTo(0, 0);
  if (here === "posts" && data) drawPosts();
}

async function load() {
  try {
    const next = await ask("/api/library");
    problem(null);
    const text = JSON.stringify(next);
    if (text === snapshot) return;
    const replies = (d) => JSON.stringify([d.drafts, d.unconfirmed, d.connected]);
    const repliesChanged = !data || replies(data) !== replies(next);  // redrawing would lose an edit in progress
    snapshot = text;
    data = next;
    drawLessons();
    if (repliesChanged) drawReplies();
    if (!$("posts").hidden) drawPosts();
  } catch (error) { problem(error); }
}

let typing;
$("search").addEventListener("input", (event) => {
  clearTimeout(typing);
  const words = event.target.value.trim();
  typing = setTimeout(async () => {
    try {
      const ids = words ? await ask("/api/search?q=" + encodeURIComponent(words)) : null;
      if (words !== $("search").value.trim()) return;  // a newer search is on its way
      found = ids;
      shown = PAGE;
      if (location.hash && location.hash !== "#lessons") location.hash = "lessons";
      if (data) drawLessons();
    } catch (error) { problem(error); }
  }, 150);
});
$("more-reels").addEventListener("click", () => { shown += PAGE; drawLessons(); });
$("more-topics").addEventListener("click", () => { allTopics = !allTopics; drawTopics(); });
$("close").addEventListener("click", () => $("player").close());
$("player").addEventListener("click", (event) => { if (event.target === $("player")) $("player").close(); });
$("player").addEventListener("close", () => { const v = document.querySelector("#player video"); v.pause(); v.removeAttribute("src"); v.load(); });
addEventListener("hashchange", page);
addEventListener("focus", load);  // Claude may have learned something while this was in the background
phone.addEventListener("change", () => data && drawTopics());
page();
load();
