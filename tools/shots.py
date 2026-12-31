#!/usr/bin/env python3
"""shots.py: the one-pager's pictures (docs/img/*.png), taken in VMC10
(headless): INSTALL's last screen, BANKTEST after it, SPEAK with lines
typed.

  python3 tools/shots.py CARDDIR BANKTEST.BIN [votrax]

votrax: the Votrax package's (docs/img/v*.png: its INSTALL writes ten banks)

Public domain (Unlicense)."""
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
VMC10 = os.environ.get("VMC10", os.path.expanduser("~/vmc10-linux"))
IMG = os.path.join(ROOT, "docs", "img")
FRAME = (32, 24, 288, 216)      # (the 256x192 picture in the 320x240 frame)
INSTALL = ['type:RUN "INSTALL"\n', "frames:900", "hold:Y,6", "frames:2700"]
LINES = ["HELLO. I AM YOUR MC-10.", "MY VOICE IS AN SP0256-AL2.", "IT COSTS $25.99, OR 10% OFF!"]


def shot(name, card, cmds):
    tmp = tempfile.mkdtemp()
    ppm = os.path.join(tmp, name + ".ppm")
    subprocess.run([os.path.join(VMC10, "build", "headless"), os.path.join(VMC10, "roms", "MC10.BIN"),
                    "mcx32sd:" + os.path.join(VMC10, "roms", "mcx32sd_flash.bin"), "sd:" + card, "out:" + tmp,
                    "frames:150"] + cmds + ["ppm:" + ppm], capture_output=True, check=True, timeout=900)
    im = Image.open(ppm).crop(FRAME)
    im = im.resize((im.width * 2, im.height * 2), Image.NEAREST)
    im.save(os.path.join(IMG, name + ".png"))
    shutil.rmtree(tmp)
    print(name)


VLINES = ["HELLO. I AM YOUR COMPUTER.", "THIS IS THE VOTRAX SC-01.", "WELCOME TO THE FUTURE."]
VINSTALL = ['type:RUN "INSTALL"\n', "frames:1000", "hold:Y,6", "frames:3200"]


def main():
    global INSTALL, LINES
    card, banktest = sys.argv[1:3]
    pre = ""
    if sys.argv[3:] == ["votrax"]:
        pre, INSTALL, LINES = "v", VINSTALL, VLINES
    os.makedirs(IMG, exist_ok=True)
    tmp = tempfile.mkdtemp()
    try:
        for f in os.listdir(card):
            shutil.copy(os.path.join(card, f), tmp)
        shutil.copy(banktest, os.path.join(tmp, "BANKTEST.BIN"))
        shot(pre + "install", tmp, INSTALL)
        shot(pre + "banktest", tmp, INSTALL + ['type:CLS:RUNM"BANKTEST"\n', "frames:600"])
        speak = INSTALL + ['type:CLS:RUNM"SPEAK"\n', "frames:200"]
        for t in LINES:
            speak += [f"type:{t}\n", "frames:500"]
        shot(pre + "speak", tmp, speak)
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
