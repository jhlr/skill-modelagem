"""Catalog of bought robot parts: the ONE place their sizes live, each with its source. All in mm.

    from robot_parts import PARTS, volume
    PARTS["tt_motor"].box()          # (x, y, z) envelope
    volume(3, "tt_motor", (0, 40, -22.5), "#e0b212")   # part for the 3D viewer and the collision test

`status` says how far to trust the numbers: "datasheet" = manufacturer drawing or datasheet opened and read;
"page" = store or listing page opened; "search" = seen only in a search result summary. Nothing here was measured on a
real part (web research of 2026-11-28, not re-checked link by link): measure before cutting, above all what `note` flags
with MEDIR. To add a part, follow robots.md.
"""
from typing import Literal, NamedTuple

from shapely.geometry import Point, Polygon, box

from assembly3d import part

Status = Literal["datasheet", "page", "search"]
XY = tuple[float, float]


class Bought(NamedTuple):
    status: Status
    source: str
    dims: dict[str, float]               # "x", "y", "z" = envelope; other names are explained in `note`
    note: str = ""
    holes: tuple[XY, ...] = ()           # mounting holes, in the frame the note gives
    # for `bom`: None = nobody recorded it. Any value above zero needs data_source (datasheet link, or "pesado/medido" + date)
    mass_g: float | None = None
    current_ma: float | None = None      # typical draw in use; 0 for passive parts
    peak_ma: float | None = None         # stall or start; 0 for passive parts
    capacity_mah: float | None = None    # batteries
    data_source: str = ""

    def face(self) -> XY:
        return self.dims["x"], self.dims["y"]

    def box(self) -> tuple[float, float, float]:
        return self.dims["x"], self.dims["y"], self.dims["z"]


PARTS: dict[str, Bought] = {
    # ---- motors, servos, wheels ----
    "tt_motor": Bought("datasheet", "https://handsontec.com/dataspecs/motor_fan/Dual%20Shaft%20Mini%20Gear%20Motor.pdf",
                       {"x": 18.8, "y": 70.0, "z": 22.5, "axle_from_end": 11.0, "screw_from_axle": 20.6, "screw_half_gap": 8.75},
                       "yellow gear motor; axle_from_end (axle to the short end) has no recorded source: MEDIR"),
    "tt_wheel_65": Bought("page", "https://handsontec.com/index.php/product/65mm-yellow-rim-rubber-wheel-for-robotics-car-2-pcs/",
                          {"diameter": 65.0, "width": 26.6}, "yellow rim rubber wheel", current_ma=0, peak_ma=0),
    "sts3215": Bought("datasheet", "https://files.seeedstudio.com/products/Feetech/108090023_STS3215-C001_Datasheet.pdf",
                      {"x": 35.0, "y": 45.2, "z": 24.8}, "lying on its side; datasheet width is 24.7, 24.8 keeps a margin"),
    "mg996r": Bought("page", "https://towerpro.com.tw/product/mg996r/", {"x": 20.0, "y": 40.7, "z": 42.9}, "ears not included"),
    "sg90": Bought("datasheet", "https://handsontec.com/dataspecs/motor_fan/SG90-Servo.pdf",
                   {"x": 12.2, "y": 32.4, "z": 31.0}, "with ears and shaft"),
    "caster_swivel": Bought("page", "https://www.handsontec.com/dataspecs/robotics/caster%20wheels.pdf",
                            {"x": 38.0, "y": 32.0, "z": 33.0, "hole_gap_x": 30.0, "hole_gap_y_min": 23.0, "hole_gap_y_max": 24.0},
                            "x, y = mounting plate, z = total height (listings 30 to 33); sources disagree on hole_gap_y",
                            current_ma=0, peak_ma=0),
    "bearing_61812": Bought("search", "https://uk.rs-online.com/web/p/ball-bearings/2076977",
                            {"outer": 78.0, "inner": 60.0, "z": 10.0}, "deep groove ball bearing, catalogue size",
                            current_ma=0, peak_ma=0),
    # ---- power ----
    "battery_4xaa_open": Bought("page", "https://www.pololu.com/product/1153/specs", {"x": 63.0, "y": 58.0, "z": 16.0},
                                "open holder, largest of three listings; the one with lid and switch is bigger",
                                current_ma=0, peak_ma=0),
    "lipo_2s": Bought("search", "https://hobbyking.com/en_us/turnigy-1500mah-2s-25c-lipoly-battery.html",
                      {"x": 73.0, "y": 36.0, "z": 19.0}, "1000 to 1500 mAh, largest of four listings, no wires",
                      current_ma=0, peak_ma=0),
    "switch_kcd11": Bought("search", "https://probots.co.in/rocker-switch-mini-on-off-spst-2-pin-kcd11.html",
                           {"x": 9.0, "y": 13.5}, "panel cut-out; listings 8-10.5 x 12-15: MEDIR",
                           current_ma=0, peak_ma=0),
    # ---- boards ----
    "arduino_uno": Bought("datasheet", "https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf",
                          {"x": 53.4, "y": 68.6, "z": 1.6}, "holes: x from the digital-pin edge, y from the USB end",
                          ((2.54, 15.24), (50.8, 13.97), (17.78, 66.04), (45.72, 66.04))),
    "esp32_devkit30": Bought("page", "https://mischianti.org/doit-esp32-dev-kit-v1-high-resolution-pinout-and-specs/",
                             {"x": 52.0, "y": 28.5, "z": 1.6}),
    "tb6612_driver": Bought("search", "", {"x": 21.0, "y": 21.0, "z": 5.0},
                            "envelope of listings from 15 x 20 to 21 x 20, no link recorded; height without pins: MEDIR"),
    "tca9548a_mux": Bought("search", "https://makerlab.ph/products/tca9548a-i2c-8-ch-multiplexer-module", {"x": 21.4, "y": 31.5}),
    "gy521_imu": Bought("search", "https://openelab.io/products/wheeltec-gy-521-mpu-6050", {"x": 15.5, "y": 20.5}),
    # ---- sensors ----
    "hcsr04_can": Bought("datasheet",
                         "https://docs.sparkfun.com/SparkFun_Ultrasonic_Distance_Sensor-Qwiic/assets/component_documentation/TCT40-16-T-R.pdf",
                         {"diameter": 16.0, "z": 12.0}, "one ultrasonic can (generic TCT40-16); the 45 x 20 board is separate"),
    "vl53l0x_module": Bought("page", "https://www.eletrogate.com/modulo-gy-vl53l0xv2-sensor-de-distancia-laser-black",
                             {"x": 4.0, "y": 25.0, "z": 13.0, "hole_gap": 19.0}, "standing; hole_gap from one listing: MEDIR"),
    "tcrt5000_module": Bought("search", "", {"x": 14.0, "y": 32.0, "z": 7.0},
                              "reflectance module, no link recorded; width and height: MEDIR"),
    "qtr8_bar": Bought("datasheet", "https://pololu.com/file/0J1288/qtr-8x-reflectance-sensor-array-dimensions.pdf",
                       {"x": 75.0, "y": 13.0, "z": 5.0}, "drawing says 74.9 x 12.7; z assumed"),
    "tcs34725_color": Bought("page", "https://cdn-learn.adafruit.com/assets/assets/000/013/671/medium800/light_tcscolordim.png",
                             {"x": 20.0, "y": 20.5, "z": 5.0}, "z assumed"),
}


def volume(num: int, key: str, at: tuple[float, float, float], color: str, label: str | None = None,
           ex: tuple[float, float, float] = (0, 0, 0)) -> dict[str, object]:
    """The part's envelope as a box with its low corner at `at`, axes along x, y, z (material "bought")."""
    x, y, z = PARTS[key].box()
    return part(num, label or key, box(0, 0, x, y), at, (1, 0, 0), (0, 1, 0), (0, 0, 1), z, color, ex=ex, material="bought")


def holes(key: str, at: XY, diameter: float) -> list[Polygon]:
    """Mounting holes of a part placed with its frame origin at `at`, to subtract from a plate."""
    found = PARTS[key].holes
    assert found, f"{key}: no mounting holes recorded"
    return [Point(at[0] + x, at[1] + y).buffer(diameter / 2, 24) for x, y in found]


def to_measure(keys: list[str]) -> list[str]:
    """What to check on the real parts before cutting: everything not from a datasheet, and every MEDIR note."""
    return [f"{k} ({p.status}){': ' + p.note if p.note else ''}" for k in keys
            for p in [PARTS[k]] if p.status != "datasheet" or "MEDIR" in p.note]
