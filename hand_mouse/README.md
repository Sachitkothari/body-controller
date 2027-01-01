# Hand Mouse for Dota 2 (trial)

Play with your hands in the air. Your webcam watches both hands and turns them into a mouse and keyboard. There is no driver to install.

This is a separate app from Body Controller. You need a 64-bit Windows PC and a webcam.

## Start

1. Extract the whole zip file, then open the new folder.
2. Open **1_teach_my_taps.bat** and follow the steps. It takes about 30 seconds and learns how your thumb taps look. You only do this once.
3. Open **2_practice.bat**. It is target practice and never touches your real mouse.
4. When you are comfortable, open **3_play_dota.bat**, then start a Dota 2 match against bots.

Each time you practise or play, hold both hands up, apart. Rest your elbows on something. Keep still for about a second: this spot becomes the middle for each hand.

Your fingers can point up, down or sideways. Teach the app with your hands the way you will hold them when playing. If you change that later, teach it again.

## Mouse

| Do this | Result |
|---|---|
| Move your right hand | Moves the mouse |
| Left thumb taps the base of your index finger | Right-click: move or attack |
| Left thumb taps the base of your middle finger | Left-click: select, buy, level up |

You can tap the middle of the finger instead of the base. Just teach it that way.

## Abilities and items

Push your **left hand** in a direction. Your thumbs choose which set of buttons you get:

| Thumb | Push left | Push up | Push right | Push down |
|---|---|---|---|---|
| Thumbs relaxed | Q | W | E | R |
| **Left** thumb on **ring** finger | D | | F | |
| **Right** thumb on **index** finger | Z (item 1) | X (item 2) | C (item 3) | V (item 4) |
| **Right** thumb on **middle** finger | B (item 5) | N (item 6) | 0 (neutral item) | T (town portal) |

Put your thumb in place first, then push. The camera picture shows the letters you would get right now. Bring your left hand back to the middle before pushing again.

## Take a break or stop

- **Break:** lower both hands. After 2 seconds the app forgets your middle positions. Raise your hands and keep still to continue.
- **Use your normal mouse:** lower your right hand.
- **Stop:** press Ctrl + Alt + Q, or close the black window. While teaching or practising, press Esc.

## Dota 2 settings

- **Video:** set the display mode to **Borderless Window**, so the small camera picture stays visible.
- **Hotkeys:** check that abilities are Q, W, E, D, F, R, items are Z, X, C, V, B, N, and the town portal scroll is T. Set the neutral item to **0** yourself.
- **Quick Cast:** turn it on for abilities and items, so a push casts straight at your cursor.
- **Hero:** start with one that has few buttons to press, such as Wraith King or Sniper.

To use other keys, change them in `settings.toml`.

## If something goes wrong

Change these in `settings.toml` with Notepad, save, and restart the app.

| What happens | What to do |
|---|---|
| Taps happen by accident, or the wrong finger is picked | Teach your taps again, with your thumb further from your fingers when relaxed. If it continues, make `ease` smaller |
| Taps don't register | Make `ease` bigger |
| Your hands aren't found | Move closer or add more light |
| Your arm moves too much | Make `reach` smaller |
| The cursor is hard to place exactly | Sit closer to the camera, or make `reach` bigger |
| The cursor shakes | Make `smooth` smaller, or add more light |
| Abilities happen by accident | Make `push` bigger |
| The wrong camera opens | Set `index` to 1 or 2 |
| The mouse works on the desktop but not in the game | Start Dota 2 and Steam normally, not as administrator |

Windows may say it does not recognise the app, because it is not signed by a registered company. If you are happy to run it, choose **More info**, then **Run anyway**.

## Before you play online

Each move does one thing, and the app never reads the game or acts by itself. Still, no official Valve rule about this kind of input was found, so start with bot matches. Don't use it with League of Legends or Valorant: players report that their anti-cheat ignores this kind of mouse input.
