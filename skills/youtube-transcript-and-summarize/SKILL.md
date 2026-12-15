---
name: youtube-transcript-and-summarize
description: Fetch YouTube subtitles for one or more videos and summarize their actual content. Use for video briefs, interviews, or comparisons based on subtitles.
compatibility: Requires the youtube-transcript tool and access to the requested videos.
---

# Summarize YouTube Subtitles

1. Collect the user's YouTube URLs or video IDs. The subtitle tool accepts one video through `input`, several through `inputs`, or a selected list file through `inputs_file`.
2. Call `youtube-transcript` with the selected inputs. Prefer `zh-Hans,zh,en,ja` unless the user supplies a language order. Request `output_mode=plain-text` and `include_transcript_text=true` when the subtitles fit the task's context budget. For longer material, use the saved transcript or complete tool result where access is available.
3. Summarize the retrieved subtitles in the current conversation. Give an overview, the main points, and a per-video summary when there is more than one video. Compare common themes when useful.
4. Name videos with missing, failed, or truncated subtitles. Use only the subtitle material you actually received, and save a summary file only when requested.

If the user asks for extraction only, return the tool's subtitle result without adding a summary.
