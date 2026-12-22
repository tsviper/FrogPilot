"""One-time road test (tsviper fork): which timing of the "slower" button does this Suburban accept, if any?

Every two seconds it makes one press in the next style and logs which one, so the recording shows whether the set speed
followed. Only "slower" is ever pressed, at most 5 mph below what the driver chose and never below 45 mph.
This is for a single test drive. It replaces following the car ahead and must not stay in the normal build."""
from collections import namedtuple

from openpilot.common.swaglog import cloudlog

MIN_SET_SPEED = 45     # mph
MAX_DROP = 5           # mph below the speed the driver chose
REST_FRAMES = 200      # 2 s between presses, so each change has one possible cause
WHEEL_TIMEOUT = 6      # frames without a wheel message, which normally comes every 3

# offsets: frames after a wheel message to send on. The truck gets it about 2 frames later, so offset 2 lands just after the
#   next wheel message and offset 1 just before it.
# messages: wheel messages the press lasts, the driver's own last 3 to 7
# counter: "wheel" continues the wheel's count, "same" repeats it, "own" counts up with every message sent
Style = namedtuple("Style", ("name", "offsets", "messages", "counter", "offset_checksum", "copies"))
STYLES = (
  Style("fill", (0, 1, 2), 8, "wheel", False, 1),
  Style("fill_long", (0, 1, 2), 14, "wheel", False, 1),
  Style("just_after", (2,), 8, "wheel", False, 1),
  Style("just_before", (1,), 8, "wheel", False, 1),
  Style("fill_same", (0, 1, 2), 8, "same", False, 1),
  Style("fill_own", (0, 1, 2), 8, "own", False, 1),
  Style("double", (0, 1, 2), 8, "wheel", False, 2),
  Style("fill_offset", (0, 1, 2), 8, "wheel", True, 1),
)


class ButtonTest:
  def __init__(self):
    self.presses = 0
    self.style = None
    self.messages = 0
    self.wheel_counter = None
    self.wheel_frame = 0
    self.own_counter = 0
    self.next_frame = REST_FRAMES
    self.chosen = 0

  def allowed(self, set_speed):
    return set_speed > MIN_SET_SPEED and set_speed > self.chosen - MAX_DROP

  def update(self, frame, wheel_counter, driver_pressing, ready, set_speed):
    """The (counter, offset_checksum) of every "slower" message to send in this frame"""
    new_message = wheel_counter != self.wheel_counter
    if new_message:
      self.wheel_counter = wheel_counter
      self.wheel_frame = frame
    since_wheel = frame - self.wheel_frame

    if driver_pressing or not ready:
      # The driver always wins, and whatever the speed is set to afterwards is the new choice
      self.style = None
      self.chosen = 0
      self.next_frame = frame + REST_FRAMES
      return []
    if self.style is None:
      # Until the first press after that, follow the set speed. After it, only our own presses can have lowered it.
      if self.chosen == 0 and frame >= self.next_frame:
        self.chosen = set_speed
      if frame < self.next_frame or not new_message or not self.allowed(set_speed):
        return []
      self.style = STYLES[self.presses % len(STYLES)]
      self.presses += 1
      self.messages = 0
      self.own_counter = wheel_counter
      cloudlog.warning(f"button test: press {self.presses} style {self.style.name} at {set_speed}")
    elif new_message:
      self.messages += 1

    if self.messages >= self.style.messages or since_wheel > WHEEL_TIMEOUT or not self.allowed(set_speed):
      self.style = None
      self.next_frame = frame + REST_FRAMES
      return []
    if since_wheel not in self.style.offsets:
      return []

    sends = []
    for _ in range(self.style.copies):
      if self.style.counter == "own":
        self.own_counter += 1
        counter = self.own_counter
      elif self.style.counter == "same":
        counter = wheel_counter
      else:
        counter = wheel_counter + (2 if since_wheel >= 2 else 1)
      sends.append((int(counter) % 4, self.style.offset_checksum))
    return sends
