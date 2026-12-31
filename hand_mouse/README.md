# Hand Mouse for Dota 2 (trial)

Play with your hands in the air. Your webcam watches both hands and turns them into a mouse and keyboard. There is no driver to install.

This is a separate app from Body Controller. You need a 64-bit Windows PC and a webcam.

## Start

1. Extract the whole zip file, then open the new folder.
2. Open **1_practice.bat** first. It is target practice and never touches your real mouse.
3. When you are comfortable, open **2_play_dota.bat**, then start a Dota 2 match against bots.

Each time, hold both hands up, apart, with your palms facing the camera. Rest your elbows on something. Keep still for about a second: this spot becomes the middle for each hand.

## Moves

| Do this | Result |
|---|---|
| Move your right hand | Moves the mouse |
| Left thumb touches index finger | Right-click: move or attack |
| Left thumb touches middle finger | Left-click: select, buy, level up |
| Push your left hand left | Q |
| Push your left hand up | W |
| Push your left hand right | E |
| Push your left hand down | R |

After pushing, bring your left hand back to the middle before pushing again.

## Take a break or stop

- **Break:** lower both hands. After 2 seconds the app forgets your middle positions. Raise your hands and keep still to continue.
- **Use your normal mouse:** lower your right hand.
- **Stop:** press Ctrl + Alt + Q, or close the black window. In practice, press Esc.

## Dota 2 settings

- **Video:** set the display mode to **Borderless Window**, so the small camera picture stays visible.
- **Hotkeys:** turn on **Quick Cast** for your abilities, so a push casts straight at your cursor. Keep them on Q, W, E and R.
- **Hero:** start with one that has few buttons to press, such as Wraith King or Sniper.

## If something goes wrong

Change these in `settings.toml` with Notepad, save, and restart the app.

| What happens | What to do |
|---|---|
| Clicks happen by accident, or don't register | The camera picture shows two **fingers** numbers: thumb to index, and thumb to middle. Note them with your fingers relaxed and touching, then set `touch` between the two |
| Clicks don't let go | Make `let_go` smaller, but keep it bigger than `touch` |
| Your arm moves too much | Make `reach` smaller |
| The cursor is hard to place exactly | Make `reach` bigger |
| The cursor shakes | Make `smooth` smaller, or add more light |
| Abilities happen by accident | Make `push` bigger |
| The wrong camera opens | Set `index` to 1 or 2 |
| The mouse works on the desktop but not in the game | Start Dota 2 and Steam normally, not as administrator |

Windows may say it does not recognise the app, because it is not signed by a registered company. If you are happy to run it, choose **More info**, then **Run anyway**.

## Before you play online

Each move does one thing, and the app never reads the game or acts by itself. Still, no official Valve rule about this kind of input was found, so start with bot matches. Don't use it with League of Legends or Valorant: players report that their anti-cheat ignores this kind of mouse input.
