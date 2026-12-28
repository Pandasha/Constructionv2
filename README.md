# Panda-Construction-v2Python

Process logs, planks and limestone or work on an active Fort Forinthry project.

**[Download construction.py](construction.py?raw=true)** · BotWithUs V2 · Windows · v1.2

> [!IMPORTANT]
> **A task list takes priority over manual actions.** Leave it empty for manual mode. When the list finishes, the script stops. It won’t start the highlighted manual method.

## Install

1. Download the Python file above. If the browser displays code, use **Ctrl+S** and save it as `construction.py`.
2. Press **Win+R**, paste `%USERPROFILE%\.botwithus\scripts\python` and press **Enter**.
3. Copy the file into that folder. Check that the filename ends in `.py`.
4. Launch **Panda-Construction-v2Python** from the BotWithUs V2 script list. The window opens paused.

## Quick start · manual mode

1. At the Fort Forinthry workshop, open the bank in **Item** mode and leave free backpack slots. Bank existing output and intermediate products.
2. Page through the list with **Previous** and **Next**. Select a material and process.
3. Click **Loads** to choose 1, 2, 5, 10, 25 or 50 backpack loads. Press **Start**. Begin with one load to check the result.

**Action bar** · No bindings required. Enable navigation and unlock the stations, recipe and Construction level needed for the chosen product.

## Optional task list

Choose a workshop recipe and use **Loads** to set its target. Each load counts after a verified deposit. You can queue **Logs to planks** followed by **Planks to refined** for the same wood. Check the stock first because each load can use existing supplies.

For **Fort · active building hotspots**, use the **−10 / −1 / +1 / +10** buttons to set a Construction XP target. Start the blueprint yourself. If work finishes short of the target, start another project and resume or clear the list.

### Which bank?

Workshop jobs use the **Fort Forinthry workshop bank you open**. The script records your standing tile when it sees the bank and walks back there to open a nearby bank after production. Use **Item** mode. Starting a workshop job without an open bank pauses it. Hotspot work uses no bank. If switching between workshop and building work, prepare the project or open the bank when prompted.

### Build and run a list

1. Choose a method and target, then press **Add task**. Repeat for up to 25 tasks.
2. Open **Tasks** to review the order. Select a row and use **Up**, **Down** or **Remove**. Use **Methods** to add more.
3. Press **Start list**. The first row runs even if you last selected a different manual method.
4. Use **Pause** and **Resume list** to keep your place. If setup or a transfer needs attention, check the message before resuming. A blocked task stays first.
5. To abandon a list, pause, open **Tasks**, then press **Clear list** and **Confirm clear**. This returns you to manual mode without starting it.

Edit the order before starting. A running or paused list is locked. Lists last for the current script session only. Closing the window clears the list.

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
- **Resume** continues a manual run. **Resume list** continues the current task.
- **Check setup** means the script needs attention. Read the message, fix the issue in game and resume. See the script log for the full message.
- **XP/h** appears after 30 active seconds. Close the window to stop.

Tested offline with simulated game states. Supervise your first run and verify the result in game.
