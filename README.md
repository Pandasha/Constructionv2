# Construction

Process logs, planks and limestone or work on an active Fort Forinthry project.

**[Download construction.py](construction.py?raw=true)** · BotWithUs V2 · Windows · v1.0

## Install

1. Download the Python file above. If the browser displays code, use **Ctrl+S** and save it as `construction.py`.
2. Press **Win+R**, paste `%USERPROFILE%\.botwithus\scripts\python` and press **Enter**.
3. Copy the file into that folder. Check that the filename ends in `.py`.
4. Launch **Construction** from the BotWithUs V2 script list. The window opens paused.

## Quick start

1. At the Fort Forinthry workshop, open the bank in **Item** mode and leave free backpack slots. Bank existing output and intermediate products.
2. Page through the list with **Previous** and **Next**. Select a material and process.
3. Click **Loads** to choose 1, 2, 5, 10, 25 or 50 backpack loads. Press **Start**. Begin with one load to check the result.

**Action bar** · No bindings required. Enable navigation and unlock the stations, recipe and Construction level needed for the chosen product.

## Workshop methods

| Method | Input | Station |
| --- | --- | --- |
| Logs to planks | Matching logs | Sawmill |
| Planks to refined | 4 matching planks per refined plank | Sawmill |
| Refined to frames | 3 matching refined planks per frame | Woodworking bench |
| Logs to frames | 12 matching logs per frame | Sawmill, then woodworking bench |
| Limestone bricks | Limestone | Stonecutter |
| Stone wall segments | Limestone bricks | Stonecutter |

A **load** uses the available backpack space and bank stock in complete recipe groups. For example, 24 oak logs make two oak frames in one load. The script checks the recipe before starting production and counts the load once it sees the finished items reach the bank.

Available woods include regular, oak, willow, teak, maple, acadia, mahogany, yew, magic, elder and eternal magic.

## Fort building hotspots

Start a blueprint yourself, close the bank and stand beside your active project. Select **Fort · active building hotspots** and press **Start**. The script prefers a hotspot labelled optimal, otherwise it takes the nearest matching hotspot. When hotspots disappear, check the project in game. This mode does not start another blueprint.

## Controls and troubleshooting

- **Pause** stops new actions. A game action already in progress may finish.
- **Resume** continues the selected method. Changing methods starts a fresh run.
- **Check setup** means the script needs attention. Read the message, fix the issue in game and resume. See the script log for the full message.
- **XP/h** appears after 30 active seconds. Close the window to stop.

Tested offline with simulated game states. Supervise your first run and verify the result in game.
