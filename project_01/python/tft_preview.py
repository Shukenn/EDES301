#!/usr/bin/env python3
"""
tft_preview.py
Live camera preview on the 2.0" ST7789 TFT (240x320) over SPI0.

Wiring (from the project notes)
    TFT VCC  -> P1_14 (3.3V)        TFT GND   -> P1_22 (GND)
    TFT SCK  -> P1_8  (SPI0 clock)  TFT SDI   -> P1_12 (SPI0 MOSI)
    TFT CS   -> P1_6  (SPI0 CS)     TFT DC    -> P2_6  (GPIO)
    TFT RESET-> P2_8  (GPIO)        TFT LED   -> 3.3V
    Camera   -> USB1 (P1_5..P1_15), shows up as /dev/video0

Needs: python3-opencv, python3-spidev (or pip3 install spidev), Adafruit_BBIO
Run:   python3 tft_preview.py        (Ctrl+C to stop)

If the picture is wrong, change the settings in the TUNING block:
    colors look swapped (blue sky looks orange)  -> flip SWAP_RB
    colors look like a photo negative            -> flip INVERT
    image upside down / mirrored                 -> try other MADCTL values
"""
import subprocess
import time

import numpy as np
import cv2
import spidev
import Adafruit_BBIO.GPIO as GPIO

# ---------------------------------------------------------------------------
# Hardware settings
# ---------------------------------------------------------------------------
SPI_BUS   = 0            # SPI0 -> /dev/spidev0.0 (check with: ls /dev/spidev*)
SPI_DEV   = 0
SPI_HZ    = 24000000     # drop to 8000000 if the picture is garbled
DC_PIN    = "P2_6"
RST_PIN   = "P2_8"
CAMERA    = 0            # /dev/video0

# Landscape: the panel is 240x320 natively; MADCTL rotates it to 320x240
WIDTH, HEIGHT = 320, 240

# ---------------------------------------------------------------------------
# TUNING: cheap ST7789 boards differ, adjust these if the image looks wrong
# ---------------------------------------------------------------------------
MADCTL  = 0x60           # 0x60 = landscape. Others to try: 0xA0, 0x00, 0xC0
INVERT  = True           # most IPS ST7789 panels need inversion ON
SWAP_RB = False          # set True if red and blue are swapped


# ---------------------------------------------------------------------------
# Minimal ST7789 driver
# ---------------------------------------------------------------------------
class ST7789:
    def __init__(self):
        GPIO.setup(DC_PIN, GPIO.OUT)
        GPIO.setup(RST_PIN, GPIO.OUT)

        self.spi = spidev.SpiDev()
        self.spi.open(SPI_BUS, SPI_DEV)
        self.spi.max_speed_hz = SPI_HZ
        self.spi.mode = 0

        self.reset()
        self.init_panel()

    def command(self, cmd, data=None):
        GPIO.output(DC_PIN, GPIO.LOW)          # DC low = command
        self.spi.writebytes([cmd])
        if data:
            GPIO.output(DC_PIN, GPIO.HIGH)     # DC high = data
            self.spi.writebytes(list(data))

    def reset(self):
        GPIO.output(RST_PIN, GPIO.HIGH)
        time.sleep(0.05)
        GPIO.output(RST_PIN, GPIO.LOW)
        time.sleep(0.05)
        GPIO.output(RST_PIN, GPIO.HIGH)
        time.sleep(0.15)

    def init_panel(self):
        self.command(0x01)                     # SWRESET
        time.sleep(0.15)
        self.command(0x11)                     # SLPOUT (wake up)
        time.sleep(0.12)
        self.command(0x3A, [0x55])             # COLMOD: 16-bit color (RGB565)
        self.command(0x36, [MADCTL])           # MADCTL: rotation / mirroring
        self.command(0x21 if INVERT else 0x20) # INVON / INVOFF
        self.command(0x13)                     # NORON (normal display)
        self.command(0x29)                     # DISPON
        time.sleep(0.05)

    def set_window(self, x0, y0, x1, y1):
        self.command(0x2A, [x0 >> 8, x0 & 0xFF, x1 >> 8, x1 & 0xFF])  # columns
        self.command(0x2B, [y0 >> 8, y0 & 0xFF, y1 >> 8, y1 & 0xFF])  # rows
        self.command(0x2C)                                            # RAMWR

    def show_rgb(self, rgb):
        """Send a HEIGHT x WIDTH x 3 uint8 RGB array to the screen."""
        self.set_window(0, 0, WIDTH - 1, HEIGHT - 1)
        GPIO.output(DC_PIN, GPIO.HIGH)
        self.spi.writebytes2(rgb_to_565(rgb))   # writebytes2 handles big buffers

    def close(self):
        self.spi.close()
        GPIO.cleanup()


def rgb_to_565(rgb):
    """RGB888 (H x W x 3) -> big-endian RGB565 bytes for the ST7789."""
    r = rgb[:, :, 0].astype(np.uint16)
    g = rgb[:, :, 1].astype(np.uint16)
    b = rgb[:, :, 2].astype(np.uint16)
    if SWAP_RB:
        r, b = b, r
    pixel = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return pixel.astype(">u2").tobytes()      # high byte first


def config_pins():
    """Set SPI0 pin modes (same as running config-pin by hand)."""
    for pin, mode in [("P1_08", "spi_sclk"), ("P1_12", "spi"),
                      ("P1_06", "spi_cs"), ("P2_06", "gpio"), ("P2_08", "gpio")]:
        subprocess.run(["config-pin", pin, mode],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------------------
# Main: camera -> screen
# ---------------------------------------------------------------------------
def main():
    config_pins()
    tft = ST7789()

    cam = cv2.VideoCapture(CAMERA)
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
    if not cam.isOpened():
        raise SystemExit("Could not open camera /dev/video{}".format(CAMERA))

    print("Preview running. Ctrl+C to stop.")
    frames, t0 = 0, time.time()
    try:
        while True:
            ok, frame = cam.read()
            if not ok:
                print("Camera read failed, retrying...")
                time.sleep(0.1)
                continue

            if frame.shape[1] != WIDTH or frame.shape[0] != HEIGHT:
                frame = cv2.resize(frame, (WIDTH, HEIGHT))
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            # ---- glitch effects will go here later ----

            tft.show_rgb(rgb)

            frames += 1
            if frames % 30 == 0:
                print("{:.1f} fps".format(frames / (time.time() - t0)))

    except KeyboardInterrupt:
        pass
    finally:
        cam.release()
        tft.close()
        print("Stopped.")


if __name__ == "__main__":
    main()
