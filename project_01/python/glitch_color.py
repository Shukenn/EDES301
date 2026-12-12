#!/usr/bin/env python3
"""
glitch_color.py
Recolor an image on the GPU (OpenGL) using three "potentiometer" values,
one per color channel (R, G, B).

Laptop version: keyboard keys stand in for the pots, so you can develop
the shader while the PocketBeagle is out of action.

    Q / A   red   pot up / down
    W / S   green pot up / down
    E / D   blue  pot up / down
    M       toggle wrap mode (fold back past white) vs clip mode
    R       reset all pots to 0
    P       save the current frame to output.png
    Esc     quit

Install:  pip3 install pygame PyOpenGL pillow numpy
Run:      python3 glitch_color.py photo.jpg
"""
import argparse
import ctypes

import numpy as np
import pygame
from pygame.locals import DOUBLEBUF, OPENGL
from OpenGL.GL import *
from PIL import Image


# ---------------------------------------------------------------------------
# Shaders
#
# Written in the GLSL subset shared by desktop OpenGL 2.1 and OpenGL ES 2.0
# (no #version line, attribute/varying, texture2D, gl_FragColor), so the
# same source should compile on a laptop and on the PocketBeagle's SGX530.
# ---------------------------------------------------------------------------
VERT_SRC = """
attribute vec2 a_pos;
attribute vec2 a_uv;
varying vec2 v_uv;

void main() {
    v_uv = a_uv;
    gl_Position = vec4(a_pos, 0.0, 1.0);
}
"""

FRAG_SRC = """
#ifdef GL_ES
precision mediump float;
#endif

uniform sampler2D u_image;
uniform vec3  u_gain;   // per-channel gain; 1.0 = unchanged
uniform float u_wrap;   // 1.0 = wrap past white, 0.0 = clip at white
varying vec2 v_uv;

void main() {
    vec3 c = texture2D(u_image, v_uv).rgb * u_gain;

    // Wrap: only values that went past 1.0 fold back to dark.
    // (step keeps an untouched white pixel white instead of turning it black)
    vec3 wrapped = mix(c, fract(c), step(1.0001, c));
    vec3 clipped = clamp(c, 0.0, 1.0);

    gl_FragColor = vec4(mix(clipped, wrapped, u_wrap), 1.0);
}
"""

# Pot value (0-255) -> channel gain. 0 = unchanged (1x), 255 = 4x.
GAIN_MIN = 1.0
GAIN_MAX = 4.0

MAX_WIDTH = 640          # display size cap; use 320 on the board
POT_STEP  = 3            # how fast a held key moves a pot, per frame


def pot_to_gain(value):
    return GAIN_MIN + (GAIN_MAX - GAIN_MIN) * value / 255.0


# ---------------------------------------------------------------------------
# Pot sources: swap KeyboardPots for BoardPots when the PocketBeagle is back
# ---------------------------------------------------------------------------
class KeyboardPots:
    """Simulated pots driven by the keyboard. Values 0-255."""

    KEYS = [(pygame.K_q, pygame.K_a),   # red
            (pygame.K_w, pygame.K_s),   # green
            (pygame.K_e, pygame.K_d)]   # blue

    def __init__(self):
        self.values = [0, 0, 0]

    def update(self):
        held = pygame.key.get_pressed()
        for i, (up, down) in enumerate(self.KEYS):
            if held[up]:
                self.values[i] = min(255, self.values[i] + POT_STEP)
            if held[down]:
                self.values[i] = max(0, self.values[i] - POT_STEP)

    def reset(self):
        self.values = [0, 0, 0]

    def read(self):
        return tuple(self.values)


class BoardPots:
    """Real pots on the PocketBeagle (same pins as camera.py). Values 0-255."""

    def __init__(self, pins=("P1_21", "P1_23", "P1_25")):
        import potentiometer as POT      # course library, board only
        self.pots = [POT.POT(p) for p in pins]

    def update(self):
        pass

    def reset(self):
        pass

    def read(self):
        return tuple(int(p.get_value() * 255 / 4095) for p in self.pots)


# ---------------------------------------------------------------------------
# OpenGL helpers
# ---------------------------------------------------------------------------
def compile_shader(src, kind):
    shader = glCreateShader(kind)
    glShaderSource(shader, src)
    glCompileShader(shader)
    if not glGetShaderiv(shader, GL_COMPILE_STATUS):
        raise RuntimeError("Shader compile error:\n" +
                           glGetShaderInfoLog(shader).decode())
    return shader


def build_program():
    prog = glCreateProgram()
    glAttachShader(prog, compile_shader(VERT_SRC, GL_VERTEX_SHADER))
    glAttachShader(prog, compile_shader(FRAG_SRC, GL_FRAGMENT_SHADER))
    glBindAttribLocation(prog, 0, "a_pos")
    glBindAttribLocation(prog, 1, "a_uv")
    glLinkProgram(prog)
    if not glGetProgramiv(prog, GL_LINK_STATUS):
        raise RuntimeError("Program link error:\n" +
                           glGetProgramInfoLog(prog).decode())
    return prog


def load_texture(img):
    """Upload a PIL RGB image as a texture. Settings are GLES2-safe."""
    data = np.asarray(img, dtype=np.uint8)
    tex = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex)
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
    # Non-power-of-two sizes on GLES2 need CLAMP_TO_EDGE and no mipmaps
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB, img.width, img.height, 0,
                 GL_RGB, GL_UNSIGNED_BYTE, data)
    return tex


def make_quad():
    """Full-screen quad: x, y, u, v. UV (0,0) = top-left of the image."""
    verts = np.array([
        -1.0, -1.0,  0.0, 1.0,
         1.0, -1.0,  1.0, 1.0,
        -1.0,  1.0,  0.0, 0.0,
         1.0,  1.0,  1.0, 0.0,
    ], dtype=np.float32)
    vbo = glGenBuffers(1)
    glBindBuffer(GL_ARRAY_BUFFER, vbo)
    glBufferData(GL_ARRAY_BUFFER, verts.nbytes, verts, GL_STATIC_DRAW)
    stride = 4 * 4
    glEnableVertexAttribArray(0)
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(0))
    glEnableVertexAttribArray(1)
    glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(8))
    return vbo


def read_frame(width, height):
    """Copy the rendered frame back from the GPU as a PIL image.
    On the board, this is the step that feeds the SPI screen."""
    glPixelStorei(GL_PACK_ALIGNMENT, 1)
    raw = glReadPixels(0, 0, width, height, GL_RGB, GL_UNSIGNED_BYTE)
    img = Image.frombytes("RGB", (width, height), raw)
    return img.transpose(Image.FLIP_TOP_BOTTOM)   # GL rows start at the bottom


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="GPU color glitch test")
    parser.add_argument("image", help="input image (jpg/png)")
    parser.add_argument("--board", action="store_true",
                        help="read real pots instead of the keyboard")
    parser.add_argument("--width", type=int, default=MAX_WIDTH,
                        help="max display width in pixels")
    args = parser.parse_args()

    img = Image.open(args.image).convert("RGB")
    if img.width > args.width:
        img = img.resize((args.width, round(img.height * args.width / img.width)))
    w, h = img.size

    pygame.init()
    pygame.display.set_mode((w, h), DOUBLEBUF | OPENGL)
    pygame.display.set_caption("Glitch color")

    prog = build_program()
    glUseProgram(prog)
    load_texture(img)
    make_quad()
    glUniform1i(glGetUniformLocation(prog, "u_image"), 0)
    loc_gain = glGetUniformLocation(prog, "u_gain")
    loc_wrap = glGetUniformLocation(prog, "u_wrap")

    pots = BoardPots() if args.board else KeyboardPots()
    wrap = True
    last_values = None
    clock = pygame.time.Clock()

    print("Q/A W/S E/D = R/G/B pots, M = wrap/clip, R = reset, P = save, Esc = quit")

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_m:
                    wrap = not wrap
                    print("Mode:", "wrap" if wrap else "clip")
                elif event.key == pygame.K_r:
                    pots.reset()
                elif event.key == pygame.K_p:
                    read_frame(w, h).save("output.png")
                    print("Saved output.png")

        pots.update()
        r, g, b = pots.read()
        if (r, g, b) != last_values:
            print("R: {0:3d}  G: {1:3d}  B: {2:3d}".format(r, g, b))
            last_values = (r, g, b)

        glUniform3f(loc_gain, pot_to_gain(r), pot_to_gain(g), pot_to_gain(b))
        glUniform1f(loc_wrap, 1.0 if wrap else 0.0)

        glClear(GL_COLOR_BUFFER_BIT)
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
        pygame.display.flip()
        clock.tick(30)

    pygame.quit()


if __name__ == "__main__":
    main()
