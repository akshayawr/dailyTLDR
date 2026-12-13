"""Makes the Sunday video from a finished podcast episode (see tldr/news/podcast.py)."""

from tldr.video.photos import add_photos
from tldr.video.render import render_video
from tldr.video.scenes import build_timeline, plan_scenes


def make_video(episode, today, output):
    """Save the video as the file `output`. Takes a few minutes. Returns its length in seconds, and the photos in it."""
    scenes = plan_scenes(episode["stories"], episode["script"], episode["notes"])
    add_photos(scenes)
    timeline = build_timeline(episode, scenes, episode["heard"])
    timeline["date"] = f"{today.day} {today:%B %Y}"
    render_video(timeline, episode["mp3"], output)
    return timeline["seconds"], [scene["photo"] for scene in scenes.values() if scene.get("photo")]
