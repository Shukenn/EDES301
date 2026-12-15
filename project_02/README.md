# EDES 301 Project 2: Etch-a-Sketch PCB
Shuken Nakamura

A PCB designed for etch-a-sketch. The board size is 4" x 5", and includes a 2.8" TFT, PocketBeagle, buttons for clearing the screen and changing color, RGB LED to show colors, USB-A port, and potentiometers for drawing.

Used the example project in the project description. 

ADAFRUIT_TFT_2.8_1770 was imported from Adafruit's Eagle design file.
POCKETBEAGLE was imported from class canvas Eagle design file.
Other parts were copied and pasted from KiCad

## Hardware

| Part | For |
|---|---|
| PocketBeagle | CPU |
| Adafruit 2.8" TFT| Screen |
| Bourns PTV09A 10k | X and Y Potentiometers |
| Omron B3F-4055 12 mm | Reset and Clear Buttons |
| 0603 LEDs | Color |
| Wurth 614004134726 USB-A | USB Port |

## Pin map

| Function | Pin |
|---|---|
| Display CLK / MISO / MOSI / CS | P1_8 / P1_10 / P1_12 / P1_6 |
| Display D/C | P1_4 |
| Display RST | P1_20 |
| Display backlight (LITE) | P1_36 |
| X knob (RV1 wiper) | P1_19 |
| Y knob (RV2 wiper) | P1_21 |
| Knob reference | P1_18, P1_17 |
| Reset button | P2_2 | 
| Color button | P2_4 | 
| Red / Green / Blue LED | P2_6 / P2_8 / P2_10 |
| USB D- / D+ | P1_9 / P1_11 |
| USB VBUS | P1_5, P1_7 |
| USB ID | P1_13|