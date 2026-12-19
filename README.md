# Fridge tracker

**An e-paper screen on the fridge that tells you what to eat first.**

Take a photo of a product and its expiry date with your phone. Claude reads both, you
check and save, and a battery-powered colour e-paper display on the fridge shows
everything sorted by expiry: expired in red, due today in yellow, the next two days in
blue, the rest in green. It works for medicine, cosmetics and household items too.

<p align="center">
  <img src="docs/screenshots/e1004-list.png" width="46%" alt="Fridge list on the 13.3 inch display: expired items in red, one due today in yellow, the next two days in blue, later items in green">
  &nbsp;&nbsp;
  <img src="docs/screenshots/phone-add-item.png" width="33%" alt="Phone page with the Snap an item button, product name, type and expiry date">
</p>

The display images in this README are real output of the server's renderer, filled with
made-up demo items.

- [How it works](#how-it-works)
- [Hardware](#hardware)
- [What the colours mean](#what-the-colours-mean)
- [Set up the server](#set-up-the-server)
- [Set up the display](#set-up-the-display)
- [Using it](#using-it)
- [Photo mode](#photo-mode)
- [Special-day screens](#special-day-screens)
- [API](#api)
- [Troubleshooting](#troubleshooting)
- [Limitations, privacy and security](#limitations-privacy-and-security)

## How it works

```mermaid
flowchart LR
  P["Phone page<br/>photo of product + date"] --> S["Server (Docker)<br/>FastAPI"]
  S <-->|reads name, type, date| C["Claude vision"]
  S --> D[("SQLite")]
  D --> R["PNG renderer<br/>six ink colours"]
  R -->|hash, then PNG| E["ESP32-S3 + e-paper<br/>ESPHome"]
  E -->|battery, wake reason, button| S
```

1. **Phone.** You open a small web page served from your own network and take one or two
   photos: the product, then the date. The phone shrinks them before uploading.
2. **Recognition.** The server sends the photos to Claude, which returns the product name
   (type first, as in "Yogurt, Greek plain"), a category, the expiry date, the date
   exactly as printed, and how sure it is. Nothing is saved until you press **Save**.
3. **Storage.** Items live in one SQLite file, `data/fridge.db`.
4. **Rendering.** The server draws the whole screen as a PNG using only the panel's six
   inks, so the microcontroller has no layout to do.
5. **Display.** The ESP32 wakes once a day at 4:00 AM and asks for a short hash of the
   current image. If the hash changed, it downloads the PNG and redraws. Then it goes back
   to deep sleep for as long as the server tells it to. Pressing a button wakes it any time.

The server owns the schedule, the layout and the button mapping, so most changes do not
need a reflash.

### What is in the repository

```
app/                     FastAPI server
  main.py                  pages, API, display endpoints
  recognize.py             photo -> name, category, date (Claude)
  render.py                the list screen
  scenes.py, schedule.py   special-day screens and the wake schedule
  photos.py                photo mode, dithering, buttons
  static/index.html        the phone page (no build step)
esphome/                 firmware configs for the two displays
specials.example.json    example special days
.env.example             all server settings
docs/screenshots/        images used here
```

## Hardware

You need one display and anything that can run a Docker container all day: a Synology NAS,
a Raspberry Pi, a mini PC.

| | Seeed reTerminal E1004 | Waveshare ESP32-S3-PhotoPainter |
|---|---|---|
| Panel | 13.3" Spectra 6, 1200x1600 | 7.3" Spectra 6, 800x480 |
| Controller | ESP32-S3, built in | ESP32-S3, built in |
| Config | `esphome/fridge-e1004.yaml` | `esphome/fridge-photopainter.yaml` |
| Server profile | `e1004` | `waveshare73-portrait` (or `waveshare73`) |
| ESPHome | 2026.7.0 or newer | 2026.9.0 or newer |

You can run both at once against the same server. Other panels work too if ESPHome can drive
them: any size can be [added as a profile](#display-endpoints).

<p align="center">
  <img src="docs/screenshots/photopainter-list.png" width="300" alt="The same list on the 7.3 inch display in portrait">
  <br><em>The same list on the 7.3" panel, 480x800 portrait</em>
</p>

## What the colours mean

| Colour | Meaning |
|---|---|
| 🟥 Red band, warning sign | Expired, with how many days ago |
| 🟨 Yellow band | Expires today |
| 🟦 Blue, "Next two days" | 1 or 2 days left |
| 🟩 Green, "Later" | 3 days or more |

The blue section follows `SOON_DAYS`: the default of 3 means 1 or 2 days left. With any other
value its heading becomes "Coming up". The number in each square is the days left. Items that
are not food get a small tag: `MED`, `CARE`, `HOME` or `OTHER`.

If the list does not fit, the most urgent items win and the footer says how many are shown.

## Set up the server

You need Docker and an Anthropic API key from the [Claude Console](https://console.anthropic.com/).
Reading photos uses the paid API; everything else runs locally.

### Any Docker host

```bash
git clone <this repository> fridge-tracker
cd fridge-tracker
cp .env.example .env      # then edit .env and set ANTHROPIC_API_KEY, TZ, DATE_ORDER
docker compose up -d --build
```

Open `http://YOUR-NAS-IP:8088` on your phone. On an iPhone, Share → **Add to Home Screen**
makes it open like an app.

### Synology

1. Copy the folder to the NAS, for example to `/volume1/docker/fridge-tracker`.
2. Copy `.env.example` to `.env` and fill it in.
3. In **Container Manager → Project → Create**, choose that folder. It finds
   `docker-compose.yml` by itself. Over SSH, `sudo docker compose up -d --build` does the same.

On DSM 6 the command is `docker-compose`, and `sudo` may not find it:

```bash
sudo env PATH=/usr/local/bin:$PATH docker-compose up -d --build
```

### Settings

All settings are environment variables in `.env`. Restart with `docker compose up -d` after
a change.

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Required for reading photos. Without it you can still type items in. |
| `TZ` | `America/Los_Angeles` | Decides what "today" is and when the display wakes |
| `DATE_ORDER` | `MDY` | How to read dates like 03/04/27: `MDY` (US) or `DMY` (Europe) |
| `SOON_DAYS` | `3` | Fewer days left than this counts as "soon" |
| `FONT_SCALE` | `1.4` | Text size on the screen: 1.0 is small, 1.8 is huge |
| `DISPLAY_TITLE` | `Fridge` | Title at the top of the screen |
| `WAKE_TIME` | `04:00` | Daily update time |
| `BATTERY_LOW_V` | `3.5` | Below this voltage the screen says "Battery low" |
| `CLAUDE_MODEL` | `claude-opus-5-5` | Model that reads the photos |
| `CLAUDE_EFFORT` | `medium` | Effort setting sent to the model |
| `DISPLAY_<NAME>` | none | Extra display profile, for example `DISPLAY_HALLWAY=800x480` |

Everything the server writes is in `data/`: the database, uploaded photos, the display state
and a short wake log. Back up that folder.

## Set up the display

1. Install [ESPHome](https://esphome.io/), for example with `pip install esphome`.
2. Create your Wi-Fi secrets. The file is ignored by git:

   ```bash
   cd esphome
   cp secrets.example.yaml secrets.yaml    # then fill in your Wi-Fi name and password
   ```

3. In the YAML for your display, change these lines at the top:

   ```yaml
   substitutions:
     server: "http://YOUR-NAS-IP:8088"
     timezone: America/Los_Angeles
   ```

4. Connect the display over USB-C and flash it:

   ```bash
   esphome run fridge-e1004.yaml          # or fridge-photopainter.yaml
   ```

Later updates can go over Wi-Fi, but only during the short time the device is awake. Press a
button first, or use USB.

The configs set no password for over-the-air updates. If others share your network, add one
under `ota:` as a `!secret`.

### Notes for the PhotoPainter

- **Getting into flash mode.** The USB port disappears while the board sleeps. Hold **BOOT**,
  press **PWR**, then let go.
- **Back up the factory firmware first** if you may want it again:
  `esptool read-flash 0 0x1000000 factory-backup.bin`.
- **Do not turn off the ALDO3 supply**, and do not hold **PWR** for 6 seconds or more. ALDO3
  feeds the audio chips on the shared I2C bus. Without it the bus hangs until USB and the battery
  are both unplugged for about a minute. The config only switches ALDO4, the panel supply.
- **Orientation.** Portrait uses `rotation: 270`; use 90 if the image is upside down. For
  landscape, set `profile: waveshare73` and `rotation: 180`.

## Using it

1. Tap **Snap an item** and photograph the product.
2. Tap **Now snap the date** and photograph the date. If it was already in the first photo, tap
   **The date is already in that photo**.
3. Check the name and date, then **Save**. The message afterwards has a **Snap next** button.

Tap **Used** or **Toss** when an item is gone; both can be undone. Tap an item to edit it.

<p align="center">
  <img src="docs/screenshots/phone-items.png" width="40%" alt="Item list on the phone with Used and Toss buttons">
  &nbsp;&nbsp;
  <img src="docs/screenshots/phone-photos.png" width="40%" alt="Photo section on the phone page">
</p>

The screen updates at 4:00 AM. To see a new item right away, press the redraw button.

### Buttons

| Action | reTerminal E1004 | PhotoPainter |
|---|---|---|
| Redraw now, or next photo in photo mode | Right white button | KEY |
| Switch between list and photos | Green button | BOOT |
| Previous photo | Left white button | none |

The device only reports which pin woke it; the server decides what that means. To change the
mapping, create `data/buttons.json` with GPIO numbers and actions (`button` is redraw/next):

```json
{"5": "mode", "4": "button", "3": "prev"}
```

That is the default. The PhotoPainter firmware reports its two buttons as 4 and 5, so one mapping
serves both displays. If a button does the wrong thing, look in `data/wakes.log` to see which
GPIO it reported.

## Photo mode

The display doubles as a picture frame. Add pictures under **Photos on the fridge** on the phone
page. The server crops each to the panel, raises contrast and colour a little, and dithers it to
the six inks. It dithers against how the inks really look, which gives more natural pictures than
pure red, green and blue.

<p align="center">
  <img src="docs/screenshots/e1004-photo-mode.png" width="46%" alt="Photo mode with a sunset picture and a red strip saying 6 items expiring soon">
  <br><em>Photo mode. The sample picture was drawn in code.</em>
</p>

In photo mode the daily update moves on to the next photo, and a red strip at the bottom tells
you when food is about to expire.

## Special-day screens

On chosen days the display shows a full-screen greeting, then returns to the list. A black strip
still says how many items to use soon, and a button press flips to the list.

<p align="center">
  <img src="docs/screenshots/special-new-year.png" width="42%" alt="Happy New Year screen with fireworks over a skyline">
  &nbsp;&nbsp;
  <img src="docs/screenshots/special-birthday.png" width="42%" alt="Happy Birthday Alex screen with a cake, bunting and confetti">
</p>

Only New Year is on by default, from midnight to 4 AM. To add your own days, copy the example into
the data folder and edit it. No restart or reflash is needed, but the display learns about a new
day at its next wake:

```bash
cp specials.example.json data/specials.json
```

```json
[
  {"name": "New Year", "scene": "new_year", "month": 1, "day": 1, "start": "00:00", "hours": 4},
  {"name": "Alex's birthday", "scene": "birthday", "title": "Alex", "month": 6, "day": 15, "start": "04:00", "hours": 11}
]
```

`title` is the name shown on the birthday screen; leave it out for a plain "Happy Birthday". This
file replaces the defaults, so keep the New Year line if you want it.

Preview a screen in a browser at `/display/e1004.png?scene=birthday&title=Alex`. To draw your own,
write a function in `app/scenes.py` and add it to `SCENES`.

## API

Interactive documentation is at `/docs` on your server.

| Request | What it does |
|---|---|
| `GET /api/items` | Current items with days left |
| `POST /api/items` | Add: `{"name", "expiry_date": "YYYY-MM-DD", "category"}` |
| `PUT /api/items/{id}` | Edit, same body |
| `POST /api/items/{id}/remove` | `{"reason": "used"}` or `"tossed"` |
| `POST /api/items/{id}/undo` | Bring a removed item back |
| `POST /api/recognize` | Multipart `photos`, 1 to 3 images; returns name, category, date |
| `GET /api/photos?profile=e1004` | Photos and the display's current mode |
| `POST /api/photos` | Multipart `files`, 1 to 20 images |
| `GET /api/photos/{id}.png` | A photo as dithered for the panel |
| `DELETE /api/photos/{id}` | Delete a photo |
| `PUT /api/display/{profile}` | `{"mode": "list"}` or `{"mode": "photos", "photo": id}` |
| `GET /api/specials` | Special days and the next scheduled wake |

Categories are `food`, `medicine`, `personal care`, `household` and `other`.

### Display endpoints

| URL | What it returns |
|---|---|
| `/display/e1004.png` | 1200x1600 portrait |
| `/display/e1004-landscape.png` | 1600x1200 (set `rotation: 90` in ESPHome) |
| `/display/waveshare73.png` | 800x480 landscape |
| `/display/waveshare73-portrait.png` | 480x800 portrait |
| `/display/<W>x<H>.png` | The list at any size, for testing |
| `/display/<profile>.hash` | What the device asks on every wake |

The hash endpoint answers `<hash> <seconds>`: redraw if the hash is new, then sleep that long. It
answers `WAIT <seconds>` if the device woke too early, which happens because the ESP32's sleep
timer drifts. The device also sends its battery voltage, wake reason and button pins.

## Troubleshooting

| Problem | Try this |
|---|---|
| The page does not open right after starting | Give the container up to a minute on a slow NAS, then check `docker compose logs` |
| "Couldn't read the photos" | Check `ANTHROPIC_API_KEY` in `.env`, the credit on your account, and the log |
| Day and month are swapped | Set `DATE_ORDER` to `DMY` or `MDY` |
| The list is a day off | Set `TZ` to your time zone |
| A new item is not on the screen | It appears at the next wake; press the redraw button to see it now |
| The display never changes | Open `/display/<profile>.png` in a browser. If that is right, check `server` in the YAML and that the display's Wi-Fi can reach the server |
| A button does the wrong thing | Check `data/wakes.log` and edit `data/buttons.json` |
| Fewer items fit than you want | Lower `FONT_SCALE` |
| ESPHome does not know the display model | Update ESPHome to the version in the [hardware table](#hardware) |
| The PhotoPainter does not appear on USB | Hold **BOOT**, press **PWR**, let go |
| The PhotoPainter log says "PMIC FAILED" | Unplug USB and the battery for a minute |

If Wi-Fi or the server is down, the display keeps its last image and tries again at 4:00 AM, or
in an hour if it does not know the time.

## Limitations, privacy and security

- **There is no login.** Anyone on your network can open the page. Keep it on your LAN and do not
  forward the port to the internet. For access from outside, use a VPN.
- **Product photos are sent to the Anthropic API** to be read. The server does not keep them.
  Pictures added for photo mode stay on your server.
- **Always check the date.** Recognition can be wrong, especially with faint or ambiguous print.
  Do not rely on this alone for medicine or food safety.
- The photo controls on the phone page steer the `e1004` profile. On another display, use its
  buttons or `PUT /api/display/<profile>`.

## License

The code is under the [MIT License](LICENSE).

The bundled [Montserrat](https://github.com/JulietaUla/Montserrat) fonts are under the SIL Open
Font License 1.1; see [`app/fonts/LICENSE-Montserrat-OFL.txt`](app/fonts/LICENSE-Montserrat-OFL.txt).
