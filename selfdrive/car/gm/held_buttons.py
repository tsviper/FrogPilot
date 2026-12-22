"""Cruise button presses for GM cars that ignore a press lasting a single message (tsviper fork).

A press is repeated once per steering wheel message, like a held button, then released before the next one.
StarPilot does the same for the Cadillac XT4."""
from openpilot.common.conversions import Conversions as CV
from openpilot.selfdrive.car.gm.values import CruiseButtons

PRESS_MESSAGES = 6     # the driver's own presses last 3 to 7
RELEASE_FRAMES = 15    # 0.15 s let go between presses, so they never look like one long hold
PRESS_TIMEOUT = 40     # 0.4 s, drop a press the wheel's messages stopped for
LOOKAHEAD = 3.0        # seconds of the wanted acceleration the set speed may lead the current speed by


def wanted_button(v_ego, set_speed, accel, max_speed, min_speed, is_metric):
  if max_speed <= 0:
    return CruiseButtons.INIT  # no maximum speed chosen

  unit = CV.MS_TO_KPH if is_metric else CV.MS_TO_MPH
  current = int(round(set_speed * unit))
  lowest = int(round(min_speed * unit))
  target = int(round(min(v_ego + LOOKAHEAD * accel, max_speed) * unit))

  if current <= lowest and accel < -1:
    return CruiseButtons.CANCEL  # can't slow any further with cruise on
  if target < current and current > lowest:
    return CruiseButtons.DECEL_SET
  if target > current and accel > 0:
    return CruiseButtons.RES_ACCEL
  return CruiseButtons.INIT


class HeldButton:
  def __init__(self):
    self.button = CruiseButtons.INIT
    self.remaining = 0
    self.start_frame = 0
    self.release_frame = -RELEASE_FRAMES
    self.wheel_counter = None
    self.wheel_frame = 0
    self.answered = True

  def update(self, frame, wheel_counter, button):
    """True if one message with this button should be sent now"""
    if wheel_counter != self.wheel_counter:
      self.wheel_counter = wheel_counter
      self.wheel_frame = frame
      self.answered = False

    if self.remaining and (button != self.button or frame - self.start_frame > PRESS_TIMEOUT):
      self.remaining = 0
      self.release_frame = frame
    if button == CruiseButtons.INIT:
      return False
    if not self.remaining:
      # canceling never waits
      if button != CruiseButtons.CANCEL and frame - self.release_frame < RELEASE_FRAMES:
        return False
      self.button = button
      self.remaining = PRESS_MESSAGES
      self.start_frame = frame

    # once per wheel message, and just after it, so it is the newest one until the wheel's next
    if self.answered or frame == self.wheel_frame:
      return False
    self.answered = True
    self.remaining -= 1
    if not self.remaining:
      self.release_frame = frame
    return True
