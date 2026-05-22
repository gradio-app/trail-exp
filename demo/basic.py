from typing import Annotated

from trail import LabelingSession, Schema, Slider


class Review(Schema):
    summary: str
    score: Annotated[int, Slider(min=0, max=10)]


session = LabelingSession(Review)
url = session.start()
print(f"trail running at {url}")
print("press Done in the browser, or Ctrl-C to stop")

try:
    session.complete().wait()
    print(f"session completed: {session.working_dir}")
except KeyboardInterrupt:
    print("interrupted")
finally:
    session.stop()
