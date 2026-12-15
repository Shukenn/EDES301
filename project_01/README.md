# EDES 301 Project 1: Glitch Camera
Shuken Nakamura

A glitch camera that allows changing the different RGB channels from the camera, a shutter button that saves the images, and a joystick that controls the tear glitch effect.
Images are saved onto the board.

Hackster.io page: https://www.hackster.io/sn107/edes-301-glitch-camera-22e2fd

## Software build instructions
Get the code onto the board by inputting this to terminal:
```
ssh debian@192.168.7.2
cd /var/lib/cloud9
git clone https://github.com/Shukenn/EDES301/tree/main/project_01
cd EDES301/project_01/python
```
Give internet access and add dependencies
```
sudo dhclient usb1
sudo apt update
sudo apt install python3-opencv
sudo python3 -m pip install spidev
```
Save photos from Cloud9

## Software operation instructions
Start the program with:
```
cd /var/lib/cloud9/EDES301/project_01/python
sudo python3 tft_preview.py
```
Save photos from Cloud9