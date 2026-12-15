#!/usr/bin/env python3
"""
--------------------------------------------------------------------------
Glitch Camera
--------------------------------------------------------------------------
License:   
Copyright 2026 Shuken Nakamura

Redistribution and use in source and binary forms, with or without 
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this 
list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice, 
this list of conditions and the following disclaimer in the documentation 
and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors 
may be used to endorse or promote products derived from this software without 
specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" 
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE 
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE 
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE 
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL 
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR 
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER 
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, 
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE 
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
--------------------------------------------------------------------------

Use the following hardware components to make a glitch camera:
  - Button
  - Green LED
  - Potentiometer (analog input)
  - TFT Display
  - Joystick
  - USB Camera

Requirements:
  - Hardware:
    - Display shows the live camera image
    - Potentiometers set the color glitch, each corresponding to RGB
      - Values pushed past white wrap back around to dark
      - All three turned all the way down is a normal image
    - Joystick sets the tear
      - At rest, no tearing
      - 16 directions based on direction of joystick
      - 8 levels of glitchiness based on how far the joystick is pushed
      - Center position is calibrated when the program starts
    - Button takes a photo
      - Saves the image as jpeg
      - Holding the button takes one photo
      - LED turns on when button is pressed to confirm shutter
  - User interaction:
    - Glitches show live
    - Button pauses the screen to show the photo that was taken
    - Photos are saved in order and in time
    - Program starts automatically on boot (see run and configure_pins.sh learned in class).
    
    
Uses:
  - Potentiometer library developed in class (potentiometer.py)
  - Adafruit_BBIO (GPIO), spidev (SPI), OpenCV (camera, image effects)
"""
# Imports
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("", "potentiometer", "python", os.path.join("python", "potentiometer")):
    sys.path.insert(0, os.path.join(HERE, sub))

import numpy as np
import cv2
import spidev
import Adafruit_BBIO.GPIO as GPIO
import potentiometer as POT

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
# Camera
DC_PIN    = "P2_6"
RST_PIN   = "P2_8"
CAMERA    = 0

# Button
BUTTON_PIN     = "P2_2"
LED_PIN        = "P2_4"
PRESSED_HIGH   = True

# Delay
REVIEW_SECONDS = 1.0
PHOTO_DIR      = os.path.join(HERE, "photos")

WIDTH, HEIGHT = 320, 240

# TFT
MADCTL  = 0x60
INVERT  = False
SWAP_RB = True

# Potentiometers
POT_PINS  = ("P1_23", "P1_25", "P1_27") #R G B
ADC_MAX   = 4095
GAIN_MIN  = 1.0
GAIN_MAX  = 4.0
DEADBAND  = 3

# Joystick
JOY_X_PIN   = "P1_19"
JOY_Y_PIN   = "P1_21"
JOY_INVERT_Y = True 
JOY_DEADZONE = 0.12
TEAR_MAX_PX  = 70
TEAR_BAND_PX = 6
TEAR_FRACTION = 0.45
TEAR_DIRS    = 16
TEAR_LEVELS  = 8
TEAR_SEED    = 7


# ---------------------------------------------------------------------------
# Classes/Functions
# ---------------------------------------------------------------------------
# For the TFT
class ST7789:
    def __init__(self):
        GPIO.setup(DC_PIN, GPIO.OUT)
        GPIO.setup(RST_PIN, GPIO.OUT)

        self.spi = spidev.SpiDev()
        self.spi.open(0, 0)
        self.spi.max_speed_hz = 24000000 # Frequency (EDIT if laggy)
        self.spi.mode = 0

        self.reset()
        self.init_panel()

    def command(self, cmd, data=None):
        GPIO.output(DC_PIN, GPIO.LOW)
        self.spi.writebytes([cmd])
        if data:
            GPIO.output(DC_PIN, GPIO.HIGH)
            self.spi.writebytes(list(data))

    def reset(self):
        GPIO.output(RST_PIN, GPIO.HIGH)
        time.sleep(0.05)
        GPIO.output(RST_PIN, GPIO.LOW)
        time.sleep(0.05)
        GPIO.output(RST_PIN, GPIO.HIGH)
        time.sleep(0.15)

    def init_panel(self):
        self.command(0x01)
        time.sleep(0.15)
        self.command(0x11)
        time.sleep(0.12)
        self.command(0x3A, [0x55])
        self.command(0x36, [MADCTL])
        self.command(0x21 if INVERT else 0x20)
        self.command(0x13)
        self.command(0x29)
        time.sleep(0.05)

    def set_window(self, x0, y0, x1, y1):
        self.command(0x2A, [x0 >> 8, x0 & 0xFF, x1 >> 8, x1 & 0xFF])
        self.command(0x2B, [y0 >> 8, y0 & 0xFF, y1 >> 8, y1 & 0xFF])
        self.command(0x2C)

    def show_rgb(self, rgb):
        self.set_window(0, 0, WIDTH - 1, HEIGHT - 1)
        GPIO.output(DC_PIN, GPIO.HIGH)
        self.spi.writebytes2(rgb_to_565(rgb))

    def close(self):
        self.spi.close()
        GPIO.cleanup()


def rgb_to_565(rgb):
    r = rgb[:, :, 0].astype(np.uint16)
    g = rgb[:, :, 1].astype(np.uint16)
    b = rgb[:, :, 2].astype(np.uint16)
    if SWAP_RB:
        r, b = b, r
    pixel = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return pixel.astype(">u2").tobytes()

# Potentiometer to Color
def pot_to_gain(value):
    return GAIN_MIN + (GAIN_MAX - GAIN_MIN) * value / 255.0


def wrap_table(gain):
    v = np.arange(256, dtype=np.float32) * gain
    wrapped = np.where(v > 255.0, np.mod(v, 255.0), v) #wraps bright colors to dark colors. tested in previous code
    return np.clip(np.round(wrapped), 0, 255).astype(np.uint8)


def build_lut(r, g, b):
    lut = np.empty((1, 256, 3), dtype=np.uint8)
    lut[0, :, 0] = wrap_table(pot_to_gain(b))
    lut[0, :, 1] = wrap_table(pot_to_gain(g))
    lut[0, :, 2] = wrap_table(pot_to_gain(r))
    return lut

# For potentiometers
class Pots:

    def __init__(self, pins=POT_PINS):
        self.pots = [POT.Potentiometer(p) for p in pins]

    def read(self):
        return tuple(int(p.get_value() * 255 // ADC_MAX) for p in self.pots)

    def cleanup(self):
        for p in self.pots:
            p.cleanup()

# For button
class Shutter:
    def __init__(self):
        GPIO.setup(BUTTON_PIN, GPIO.IN)
        GPIO.setup(LED_PIN, GPIO.OUT)
        GPIO.output(LED_PIN, GPIO.LOW)
        edge = GPIO.RISING if PRESSED_HIGH else GPIO.FALLING
        GPIO.add_event_detect(BUTTON_PIN, edge, bouncetime=300)
        os.makedirs(PHOTO_DIR, exist_ok=True)
        self.count = len([f for f in os.listdir(PHOTO_DIR) if f.endswith(".jpg")])

    def pressed(self):
        return GPIO.event_detected(BUTTON_PIN)

    def save(self, bgr_frame): # Saving to jpeg
        GPIO.output(LED_PIN, GPIO.HIGH)
        self.count += 1
        name = "glitch_{0:04d}_{1}.jpg".format(
            self.count, time.strftime("%Y%m%d_%H%M%S"))
        path = os.path.join(PHOTO_DIR, name)
        cv2.imwrite(path, bgr_frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        give_to_user(PHOTO_DIR)
        give_to_user(path)
        return path

    def led_off(self):
        GPIO.output(LED_PIN, GPIO.LOW)


def give_to_user(path): # Moves image from root
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if uid and gid:
        try:
            os.chown(path, int(uid), int(gid))
        except OSError:
            pass


# For joystick
class Joystick:
    def __init__(self, x_pin=JOY_X_PIN, y_pin=JOY_Y_PIN):
        self.x = POT.Potentiometer(x_pin)
        self.y = POT.Potentiometer(y_pin)
        samples = [(self.x.get_value(), self.y.get_value()) for _ in range(10)] # Calibration
        self.cx = sum(s[0] for s in samples) / len(samples)
        self.cy = sum(s[1] for s in samples) / len(samples)

    @staticmethod
    def _norm(value, center):
        span = center if value < center else (ADC_MAX - center)
        return max(-1.0, min(1.0, (value - center) / max(span, 1.0)))

    def read(self):
        x = self._norm(self.x.get_value(), self.cx)
        y = self._norm(self.y.get_value(), self.cy)
        return x, (-y if JOY_INVERT_Y else y)

    def cleanup(self):
        self.x.cleanup()
        self.y.cleanup()


def stick_to_key(x, y):
    mag = min(1.0, (x * x + y * y) ** 0.5)
    if mag < JOY_DEADZONE:
        return None
    level = int(round((mag - JOY_DEADZONE) / (1 - JOY_DEADZONE) * TEAR_LEVELS))
    if level == 0:
        return None
    angle = np.arctan2(y, x)
    step = int(round(angle / (2 * np.pi) * TEAR_DIRS)) % TEAR_DIRS
    return step, level

# Tears are created and saved temporarily
class TearMaps:
    def __init__(self, width=WIDTH, height=HEIGHT):
        ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
        self.xs, self.ys = xs, ys
        diag = int(np.hypot(width, height)) // TEAR_BAND_PX + 2
        rng = np.random.RandomState(TEAR_SEED)
        shift = rng.uniform(-1.0, 1.0, 2 * diag).astype(np.float32)
        shift[rng.rand(2 * diag) > TEAR_FRACTION] = 0.0
        self.shift = shift
        self.offset = diag
        self.cache = {}

    def get(self, key):
        if key not in self.cache:
            self.cache[key] = self._build(*key)
        return self.cache[key]

    def _build(self, step, level):
        theta = 2 * np.pi * step / TEAR_DIRS
        dx, dy = np.cos(theta), -np.sin(theta)
        nx, ny = -dy, dx
        across = self.xs * nx + self.ys * ny
        band = (np.floor(across / TEAR_BAND_PX).astype(np.int32) + self.offset)
        slide = self.shift[band] * (TEAR_MAX_PX * level / TEAR_LEVELS)
        map_x = self.xs - slide * dx
        map_y = self.ys - slide * dy
        return cv2.convertMaps(map_x.astype(np.float32), map_y.astype(np.float32),
                               cv2.CV_16SC2)

    def apply(self, frame, key):
        if key is None:
            return frame
        m1, m2 = self.get(key)
        return cv2.remap(frame, m1, m2, cv2.INTER_NEAREST,
                         borderMode=cv2.BORDER_REPLICATE)

# Pin configuration
def config_pins():
    for pin, mode in [("P1_08", "spi_sclk"), ("P1_12", "spi"),
                      ("P1_06", "spi_cs"), ("P2_06", "gpio"), ("P2_08", "gpio"),
                      ("P2_02", "gpio"), ("P2_04", "gpio")]:
        subprocess.run(["config-pin", pin, mode],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------------------
# Main script
# ---------------------------------------------------------------------------
def main():
    config_pins()
    tft = ST7789()
    
    # Camera setup
    cam = cv2.VideoCapture(CAMERA)
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
    if not cam.isOpened():
        raise SystemExit("Could not open camera: ".format(CAMERA))

    pots = Pots()
    values = pots.read()
    lut = build_lut(*values)
    print("R: {0:3d}  G: {1:3d}  B: {2:3d}".format(*values))

    shutter = Shutter()

    print("Calibrating joystick")
    joy = Joystick()
    tears = TearMaps()
    key = None

    print("Running. Ctrl+C to stop.")
    print("Photos in: ", PHOTO_DIR)
    frames, t0 = 0, time.time()
    try:
        while True:
            ok, frame = cam.read()
            if not ok:
                print("Camera failed")
                time.sleep(0.1)
                continue

            if frame.shape[1] != WIDTH or frame.shape[0] != HEIGHT:
                frame = cv2.resize(frame, (WIDTH, HEIGHT))

            # Color glitch: rebuild the tables only when a pot really moved
            new = pots.read()
            if max(abs(a - b) for a, b in zip(new, values)) > DEADBAND:
                values = new
                lut = build_lut(*values)
                print("R: {0:3d}  G: {1:3d}  B: {2:3d}".format(*values))
            frame = cv2.LUT(frame, lut)

            # Tear glitch: joystick picks direction and strength
            new_key = stick_to_key(*joy.read())
            if new_key != key:
                key = new_key
                if key is None:
                    print("Tear: off")
                else:
                    print("Tear: direction {0:5.1f} deg  strength {1}/{2}".format(
                        360.0 * key[0] / TEAR_DIRS, key[1], TEAR_LEVELS))
            frame = tears.apply(frame, key)

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            tft.show_rgb(rgb)

            # Shutter button
            if shutter.pressed():
                path = shutter.save(frame)
                print("Saved", path)
                time.sleep(REVIEW_SECONDS) 
                shutter.led_off()
                for _ in range(3):
                    cam.grab()
                frames, t0 = 0, time.time()
                continue
            frames += 1
            if frames == 30:
                now = time.time()
                print("{:.1f} fps".format(frames / (now - t0))) #fps every 30 sec
                frames, t0 = 0, now

    except KeyboardInterrupt:
        pass
    finally:
        cam.release()
        pots.cleanup()
        joy.cleanup()
        tft.close()
        print("Stopped.")


if __name__ == "__main__":
    main()
