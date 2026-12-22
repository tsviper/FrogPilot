"""Runs the real GM car controller and checks which cruise buttons it sends. Usage: python3 test_speed_presses_off.py /path/to/FrogPilot"""
import collections, importlib.util, re, sys, types
from pathlib import Path
from unittest.mock import MagicMock
repo = Path(sys.argv[1]); sys.dont_write_bytecode = True
source = (repo / "selfdrive/car/gm/values.py").read_text()
no_press = set(re.findall(r"CAR\.(\w+)", re.search(r"^NO_SPEED_BUTTON_CAR = (.*)$", source, re.M).group(1)))
cc_only = set(re.findall(r"CAR\.(\w+)", re.search(r"^CC_ONLY_CAR = \{(.*?)\}", source, re.M | re.S).group(1)))

def mod(name, **v):
  m = MagicMock(name=name); m.__path__ = []; m.__dict__.update(v); sys.modules[name] = m; return m
class Flag:
  def __init__(s, v): s.value = v
Flags = types.SimpleNamespace(CC_LONG=Flag(2), PEDAL_LONG=Flag(1), NO_CAMERA=Flag(4))
Buttons = types.SimpleNamespace(INIT=0, UNPRESS=1, RES_ACCEL=2, DECEL_SET=3, MAIN=5, CANCEL=6)
for n in ("numpy", "cereal", "opendbc", "opendbc.can", "opendbc.can.packer", "openpilot", "openpilot.common", "openpilot.common.conversions",
          "openpilot.common.filter_simple", "openpilot.common.numpy_fast", "openpilot.common.params", "openpilot.selfdrive",
          "openpilot.selfdrive.car.interfaces", "openpilot.selfdrive.controls", "openpilot.selfdrive.controls.lib",
          "openpilot.selfdrive.controls.lib.vehicle_model"): mod(n)
sys.modules["openpilot.selfdrive.controls.lib.vehicle_model"].ACCELERATION_DUE_TO_GRAVITY = 9.81
mod("openpilot.common.realtime", DT_CTRL=0.01)
mod("panda", ALTERNATIVE_EXPERIENCE=types.SimpleNamespace(ALWAYS_ON_LATERAL=32))
mod("openpilot.common.numpy_fast", interp=lambda *a: 0., clip=lambda x, a, b: min(max(x, a), b))
mod("openpilot.selfdrive.controls.lib.drive_helpers", apply_deadzone=lambda x, d: x)
mod("openpilot.selfdrive.car.interfaces", CarControllerBase=object)
mod("openpilot.selfdrive.car", apply_driver_steer_torque_limits=lambda *a: 0, create_gas_interceptor_command=None)
sent = collections.Counter()
class Can:
  @staticmethod
  def create_gm_cc_spam_command(*a): sent["speed press"] += 1; return []
  @staticmethod
  def create_buttons(p, CP, bus, idx, b): sent[{5: "main", 6: "cancel"}[b]] += 1; return ()
  @staticmethod
  def create_steering_control(*a): sent["steer"] += 1; return ()
  @staticmethod
  def create_pscm_status(*a): sent["pscm"] += 1; return ()
sys.modules["openpilot.selfdrive.car.gm"] = types.SimpleNamespace(gmcan=Can, __path__=[])
class P:
  STEER_STEP = 3; INACTIVE_STEER_STEP = 10; STEER_MAX = 300; NEAR_STOP_BRAKE_PHASE = .5; INACTIVE_REGEN = 0; MAX_BRAKE = 400; CAMERA_CANCEL_DELAY_FRAMES = 10
  def __init__(s, CP): pass
  def __getattr__(s, k): return 0
mod("openpilot.selfdrive.car.gm.values", DBC=collections.defaultdict(lambda: collections.defaultdict(str)), CanBus=types.SimpleNamespace(POWERTRAIN=0, CAMERA=2, CHASSIS=2, OBSTACLE=1),
    CarControllerParams=P, CruiseButtons=Buttons, GMFlags=Flags, CC_ONLY_CAR=cc_only, CAMERA_ACC_CAR=cc_only, SDGM_CAR=set(), EV_CAR=set(), NO_SPEED_BUTTON_CAR=no_press)
spec = importlib.util.spec_from_file_location("openpilot.selfdrive.car.gm.carcontroller", repo / "selfdrive/car/gm/carcontroller.py")
C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)

def drive(car, engaged, cruise):
  sent.clear()
  CP = types.SimpleNamespace(carFingerprint=car, flags=2, openpilotLongitudinalControl=True, minEnableSpeed=10.7, enableGasInterceptor=False, radarUnavailable=True,
                             networkLocation="cam", alternativeExperience=33, autoResumeSng=False, carName="gm")
  cc = C.CarController("x", CP, None)
  out = types.SimpleNamespace(vEgo=29., standstill=False, steeringTorque=0, gasPressed=False, cruiseState=types.SimpleNamespace(enabled=cruise, available=True, standstill=False, speed=29.))
  CS = MagicMock(out=out, buttons_counter=0, cruise_buttons=1, loopback_lka_steering_cmd_ts_nanos=1, loopback_lka_steering_cmd_updated=True, cam_lka_steering_cmd_counter=0, cruise_main_off_seen=True)
  act = MagicMock(accel=-1., steer=0.)
  CC = MagicMock(actuators=act, enabled=engaged, latActive=engaged, longActive=engaged, orientationNED=[], hudControl=types.SimpleNamespace(setSpeed=29., visualAlert=0))
  tog = types.SimpleNamespace(long_pitch=False, is_metric=False, volt_sng=False, sport_plus=False, stopAccel=-2)
  for i in range(1000):
    cc.update(CC, CS, i * 10_000_000 + 10**9, tog)
  return dict(sent)

assert no_press == {"CHEVROLET_SUBURBAN_CC"}
s = drive("CHEVROLET_SUBURBAN_CC", True, True); y = drive("GMC_YUKON_CC", True, True); print("engaged   Suburban", s, "| Yukon", y)
assert "speed press" not in s and "cancel" not in s and "main" not in s and y["speed press"] > 100
assert {k: v for k, v in y.items() if k != "speed press"} == s, "everything else must match"
s = drive("CHEVROLET_SUBURBAN_CC", False, True); y = drive("GMC_YUKON_CC", False, True); print("not engaged, cruise on   Suburban", s, "| Yukon", y)
assert s == y and s["cancel"] > 100
s = drive("CHEVROLET_SUBURBAN_CC", False, False); print("cruise off  ", s); assert not {"speed press", "cancel"} & set(s)
print("PASS")
