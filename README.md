# Chem-Lab Chaos

A physics-based chemistry lab simulator built with **Pygame** and **Pymunk**, inspired by the chemistry system of *Space Station 14*.

Mix base reagents in physical glass beakers, heat or cool compounds on lab equipment to catalyze reactions, and fulfill incoming chemical orders to earn credits.

## Features

- **Physics Workbench:** Pick up, drag, and position glass beakers across a 2D Pymunk physics lab bench.
- **24 Synthesizable Compounds:** Multi-step chemical reactions (medicines, acids, pyrotechnics, mutagens, and more) with dynamic mixture color blending and temperature-catalyzed syntheses.
- **Lab Stations:**
  - **Heater:** Animated hotplate burner that heats beakers up to `723 K` (`450 °C`).
  - **Cryo Cooler:** Cools beakers down to `77 K` (`-196 °C`).
  - **Delivery Pad:** Ship completed orders to earn credits and receive the next contract.
  - **Disposal Bin:** Scrap unwanted mixtures and reset with a fresh beaker.
- **In-Game Recipe Manual (`R`):** Built-in searchable/scrollable synthesis reference that pins the active order and its prerequisite steps right at the top.

## Controls

| Input | Action |
| --- | --- |
| **Left Drag** | Pick up and move a beaker |
| **Left Click (Reagent)** | Dispense `+1u` into the selected beaker (`$5/u`) |
| **Shift + Click / Right Click (Reagent)** | Dispense `+5u` at once |
| **`R`** or **RECIPES button** | Toggle the in-game Recipe Manual |
| **`F11`** or **FS button** | Toggle Fullscreen / Resizable Window |
| **`Esc`** | Close Recipe Manual or quit |

## Running Locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

## Project Structure

```text
.
├── main.py              # Game loop, Pymunk physics, UI, and rendering
├── chemistry.py         # Base reagents, reaction recipes, and mission generator
├── assets/
│   └── graphics/        # Pixel-art sprites (beakers, stations, dispenser)
├── docs/
│   └── MANUAL.pdf       # Original Polish game manual
├── requirements.txt
└── README.md
```
