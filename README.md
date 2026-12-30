# Insta Saver

<!-- mcp-name: io.github.pratham7402-del/insta-saver -->

You saved hundreds of reels. Insta Saver lets Claude watch them, keep what they teach, and answer from them later.
It saves the lessons, not the videos: you bring the files.

> "Watch my new reels."
> "What have my saved reels taught me about the first three seconds?"
> "Draft replies to the comments on my last post."

Every lesson keeps its evidence: which reel, which second, and what was said or shown there.

![The dashboard, with sample numbers](docs/dashboard.png)

**Status: early.** Watching, lessons and search are tested. The Instagram part follows Meta's documentation and is tested
against a stand-in, not yet a live account.

## How it works

1. **Bring the videos.** Put them in `~/Reels`. In the Instagram app, use Share > Download where the creator allows it.
2. **Claude watches.** The server finds the cuts and sends Claude frames with their times. Speech is turned into text on
   your computer.
3. **Claude saves lessons** in one file on your computer, `~/.insta-saver/library.db`.
4. **You ask.** Answers point to the reel and the second.

You can also import the list of everything you saved, from
[Instagram's data export](https://accountscenter.instagram.com/info_and_permissions/dyi/), to keep links and creators
with each video. Ask for the JSON format: the HTML one gives links only. Name a file after its link (`Dhix1kPBH4X.mp4`) and the two are matched.

## Install

You need Python 3.11 or newer.

```sh
git clone https://github.com/pratham7402-del/insta-saver
cd insta-saver
python3 -m venv .venv    # must be 3.11 or newer: check with python3 --version
.venv/bin/pip install '.[speech]'
claude mcp add --scope user insta-saver -- "$PWD/.venv/bin/insta-saver"
mkdir -p ~/.claude/skills && cp -r skills/insta-saver ~/.claude/skills/
```

The first video with sound downloads a speech model (about 500 MB). Set `INSTA_SAVER_MODEL=tiny` for a small one, or
install `.` instead of `'.[speech]'` to go without.

### Dashboard

Ask Claude to "open my Insta Saver dashboard", or run `.venv/bin/insta-saver dashboard`. For each month it shows the
days you had reels watched, how your skills add up, what they are about, and the replies waiting for you. Click a day or a topic to
see what is behind it, play the second a skill came from, and send, edit or discard replies. To look around first, add `--sample`.

It runs on your computer and nothing is uploaded. Every run has its own key, so other websites and other computers cannot
open it.

### Every night

Run this from cron or launchd, and ask for the summary in the morning:

```sh
claude -p "Watch up to 10 new reels in my Insta Saver library and save their lessons." \
  --allowedTools mcp__insta-saver__library,mcp__insta-saver__watch_reel,mcp__insta-saver__save_lessons
```

## Replies to your comments

Claude can read the comments on **your own** posts and draft answers. It has no tool to send them. You approve each one:

```sh
.venv/bin/insta-saver connect    # with a token from your own Meta app; it lasts 60 days
.venv/bin/insta-saver dashboard  # send, edit or discard each draft
.venv/bin/insta-saver replies    # or do it in the terminal
```

This uses Meta's
[official API](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login) and
needs a Business or Creator account. The token needs `instagram_business_basic`, `instagram_business_manage_comments` and,
for post numbers, `instagram_business_manage_insights`. It is stored in a file only you can read.

If Instagram refuses a reply, it stays a draft. If its answer is lost, you are asked to look at the post, so that nothing is
sent twice.

## What it will not do

- **Pretend to be you.** There is no automatic following, liking or commenting on other accounts, and no way around
  Instagram's checks. That misleads people and gets accounts restricted.
- **Download reels.** Instagram's terms restrict automated collection, so you bring the files.
- **Protect you from yourself.** An agent with full access to your terminal or browser could still press send for you. Keep
  `insta-saver` commands and the dashboard page out of what you allow it to use.

## Tools

| Tool | What it does |
|---|---|
| `library` | Counts, topics and videos waiting to be watched |
| `import_saved` | Add links from Instagram's export, or pasted ones |
| `watch_reel` | Frames, cuts, pace and speech of one video |
| `save_lessons` | Keep what it teaches, with evidence |
| `search_lessons` | Search every lesson |
| `open_dashboard` | Open the dashboard in your browser |
| `recent_lessons` | What was learned lately |
| `my_posts` | Your own posts and their numbers |
| `comments_to_answer` | Unanswered comments on your posts |
| `draft_reply` | Save a draft for you to approve |

To analyse a single link in more depth, see [watchreel](https://github.com/chevgan/watchreel). To publish and manage
accounts, see [instagram-mcp](https://github.com/adelaidasofia/instagram-mcp).

MIT licensed; the Plus Jakarta Sans font is under the SIL Open Font License and the Lucide icons are under the ISC License. Not affiliated with Meta or Instagram.
