"""Makes a video from a finished episode (see tldr/news/podcast.py): the Sunday one, or the daily one."""

from tldr.news.podcast import SHOWS
from tldr.video.photos import add_photos
from tldr.video.render import render_video
from tldr.video.scenes import build_timeline, plan_scenes


def make_video(episode, today, output):
    """Save the video as the file `output`. Takes a few minutes. Returns its length in seconds, and the photos in it."""
    show = episode.get("show", "sunday")
    scenes = plan_scenes(episode["stories"], episode["script"], episode["notes"], show)
    add_photos(scenes)
    timeline = build_timeline(episode, scenes, episode["heard"])
    timeline["date"] = f"{today.day} {today:%B %Y}"
    timeline["labels"] = SHOWS[show]["on_screen"]
    render_video(timeline, episode["mp3"], output)
    return timeline["seconds"], [scene["photo"] for scene in scenes.values() if scene.get("photo")]
