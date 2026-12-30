# saverecall

You saved hundreds of reels. saverecall lets Claude watch them, keep what they teach, and answer from them later.

> "Watch my new reels."
> "What have my saved reels taught me about the first three seconds?"
> "Draft replies to the comments on my last post."

Every lesson keeps its evidence: which reel, which second, and what was said or shown there.

**Status: early.** Watching, lessons and search are tested. The Instagram part follows Meta's documentation and is tested
against a stand-in, not yet a live account.

## How it works

1. **Bring the videos.** Put them in `~/Reels`. In the Instagram app, use Share > Download where the creator allows it.
2. **Claude watches.** The server finds the cuts and sends Claude frames with their times. Speech is turned into text on
   your computer.
3. **Claude saves lessons** in one file on your computer, `~/.saverecall/library.db`.
4. **You ask.** Answers point to the reel and the second.

You can also import the list of everything you saved, from
[Instagram's data export](https://accountscenter.instagram.com/info_and_permissions/dyi/), to keep links and creators
with each video. Name a file after its link (`Dhix1kPBH4X.mp4`) and the two are matched.

## Install

You need Python 3.11 or newer.

```sh
git clone https://github.com/pratham7402-del/saverecall
cd saverecall
python3 -m venv .venv
.venv/bin/pip install '.[speech]'
claude mcp add --scope user saverecall -- "$PWD/.venv/bin/saverecall"
mkdir -p ~/.claude/skills && cp -r skills/saverecall ~/.claude/skills/
```

The first video with sound downloads a speech model (about 500 MB). Set `SAVERECALL_MODEL=tiny` for a small one, or
install `.` instead of `'.[speech]'` to go without.

### Every night

Run this from cron or launchd, and ask for the summary in the morning:

```sh
claude -p "Watch up to 10 new reels in my saverecall library and save their lessons." \
  --allowedTools mcp__saverecall__library,mcp__saverecall__watch_reel,mcp__saverecall__save_lessons
```

## Replies to your comments

Claude can read the comments on **your own** posts and draft answers. It has no tool to send them. You approve each one:

```sh
.venv/bin/saverecall connect    # once, with a token from your own Meta app
.venv/bin/saverecall replies    # send, edit or discard each draft
```

This uses Meta's
[official API](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login) and
needs a Business or Creator account. The token needs `instagram_business_basic`, `instagram_business_manage_comments` and,
for post numbers, `instagram_business_manage_insights`. It is stored in a file only you can read.

## What it will not do

- **Pretend to be you.** There is no automatic following, liking or commenting on other accounts, and no way around
  Instagram's checks. That misleads people and gets accounts restricted.
- **Download reels.** Instagram's terms restrict automated collection, so you bring the files.
- **Protect you from yourself.** An agent with full access to your terminal could still open the approval step. Keep that
  command out of what you allow it to run.

## Tools

| Tool | What it does |
|---|---|
| `library` | Counts, topics and videos waiting to be watched |
| `import_saved` | Add links from Instagram's export, or pasted ones |
| `watch_reel` | Frames, cuts, pace and speech of one video |
| `save_lessons` | Keep what it teaches, with evidence |
| `search_lessons` | Search every lesson |
| `recent_lessons` | What was learned lately |
| `my_posts` | Your own posts and their numbers |
| `comments_to_answer` | Unanswered comments on your posts |
| `draft_reply` | Save a draft for you to approve |

To analyse a single link in more depth, see [watchreel](https://github.com/chevgan/watchreel). To publish and manage
accounts, see [instagram-mcp](https://github.com/adelaidasofia/instagram-mcp).

MIT licensed. Not affiliated with Meta or Instagram.
