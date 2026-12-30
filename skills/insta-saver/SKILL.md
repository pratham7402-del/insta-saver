---
name: insta-saver
description: Watch reels and short videos the user saved, keep what they teach, answer questions from them, and draft replies to comments on the user's own Instagram posts, using the insta-saver MCP server. Use when the user mentions saved reels, learning from reels, "what did I save about", a reel breakdown, or answering their Instagram comments.
---

# Insta Saver

## Watch new reels

1. `library` lists `videos_to_watch` and existing topics.
2. `watch_reel` on each. Look at the first three seconds first: what is on screen, what is said, what is promised.
3. `save_lessons` with 2 to 6 lessons. Each one is:
   - something the user could do in their next video or business, not a description of the reel
   - backed by evidence you saw or heard, with its second. If speech was not available, do not guess what was said
   - filed under an existing topic when one fits
4. A reel can be weak. Say so in the summary, and save what to avoid.

## Answer from saved reels

Use `search_lessons` with several synonyms, because it matches words. Name the reel and the second for each point. If
nothing is found, say so before adding general advice. Note when only one reel supports a claim.

With Instagram connected, `my_posts` shows whether a lesson worked for this user. A few posts are not proof.

## Dashboard

When the user wants to see or browse their library, use `open_dashboard`.

## Morning summary

`recent_lessons`, then at most five points: what is new, what repeats across reels, and one thing to try today.

## Replies

`comments_to_answer`, then `draft_reply` for the ones worth answering. Write as the user's page does: short, specific to
the comment, no invented facts, prices or promises. Skip spam. Leave complaints and personal matters to the user and say
so. Then use `open_dashboard`, where the user sends or discards each one. Do not try to send, follow, like or comment elsewhere, and do not
answer the approval prompt for them.
