# Hand Mouse for Dota 2 (trial)

Play with your hands in the air. Your webcam watches both hands and turns them into a mouse and keyboard. There is no driver to install.

This is a separate app from Body Controller. You need a 64-bit Windows PC and a webcam.

## Start

1. Extract the whole zip file, then open the new folder.
2. Open **1_practice.bat** first. It is target practice and never touches your real mouse.
3. When you are comfortable, open **2_play_dota.bat**, then start a Dota 2 match against bots.

Each time, hold both hands up, apart. Rest your elbows on something. Keep still for about a second: this spot becomes the middle for each hand. Your fingers can point up, down or sideways.

## Mouse

| Do this | Result |
|---|---|
| Move your right hand | Moves the mouse |
| Left thumb touches index fingertip | Right-click: move or attack |
| Left thumb touches middle fingertip | Left-click: select, buy, level up |

## Abilities and items

Push your **left hand** in a direction. Your thumbs choose which set of buttons you get:

| Thumb | Push left | Push up | Push right | Push down |
|---|---|---|---|---|
| Thumbs relaxed | Q | W | E | R |
| **Left** thumb to **ring** fingertip | D | Level up | F | |
| **Right** thumb to **index** fingertip | Z (item 1) | X (item 2) | C (item 3) | V (item 4) |
| **Right** thumb to **middle** fingertip | B (item 5) | N (item 6) | 0 (neutral item) | T (town portal) |

Touch first, keep touching, then push. The camera picture shows the letters you would get right now around your left hand. Under your right hand it lists the items for each finger, in yellow while that touch is detected. Bring your left hand back to the middle before pushing again.

**To level up an ability:** hold your left thumb on your ring fingertip, push up, and come back to the middle. Your next ability push levels it up, as if you held Ctrl. You have 5 seconds to choose. For Q, W, E or R, let go of your ring finger first.

Each push presses the button once. You can click while your hand is still pushed out.

## Take a break or stop

- **Pause or continue:** hold your right thumb on your right **ring** fingertip for 1 second. While paused, nothing is sent and your hands can rest. Your middle positions are kept.
- **Quick rest:** just lower your hands. Nothing happens until you raise them again.
- **Find new middle positions:** keep holding the pause touch for 5 seconds, then keep both hands still. Do this if you move your chair.
- **Use your normal mouse:** lower your right hand.
- **Stop:** press Ctrl + Alt + Q, or close the black window. In practice, press Esc.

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
| Taps happen by accident, or don't register | The bottom of the camera picture shows your live finger distances: L is your left thumb to index, middle and ring; R is your right thumb to the same three. Note them with your fingers relaxed and touching, then set `touch` between the two |
| Taps don't let go | Make `let_go` smaller, but keep it bigger than `touch` |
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
