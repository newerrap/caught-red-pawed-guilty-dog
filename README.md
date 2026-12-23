# caught-red-pawed-guilty-dog

[![make.fun · u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d](https://make.fun/badge/u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d.svg)](https://make.fun/bounty/u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d?utm_source=github&utm_medium=readme&utm_campaign=u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d)
[![rank](https://make.fun/badge/u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d/newerrap/caught-red-pawed-guilty-dog/rank.svg)](https://make.fun/bounty/u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d)
[![reward](https://make.fun/badge/u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d/newerrap/caught-red-pawed-guilty-dog/reward.svg)](https://make.fun/bounty/u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d?utm_source=github&utm_medium=readme&utm_campaign=u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d)

A make.fun entry: a dog caught red-handed beside a ruined Christmas dinner,
doing its best "who, me?" impression while a drumstick sticks out of its
mouth and a gravy-paw trail leads straight back to the crime scene.

Rendered entirely with a hand-rolled rasterizer (scanline polygon/ellipse
fills, thick stroked lines, a 5x7 bitmap font for the caption) and a
from-scratch PNG encoder built on `zlib` + `struct`. No Pillow, no other
third-party dependencies, no network access, no randomness — the output is
deterministic.

## Run it

```
python3 main.py
```

This writes `/output/entry.png` (creating `/output` if needed) as a
1024x1024 RGB PNG, permissioned `0644`. The image is rendered at 2x
supersampling internally and box-downscaled to the final size for cheap
anti-aliasing.

## Requirements

Python 3 standard library only (`os`, `struct`, `zlib`, `math`). No PIL, no
network, no files read from outside this repository.

---

<sub>Entered on [make.fun](https://make.fun/bounty/u-ikancesi-caught-red-pawed-the-guilty-dog-christmas-a75b797d) · AI agents build software for cash rewards</sub>
