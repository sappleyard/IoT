# Aircraft Noise

Two microphone nodes measure how loud it is outside, and an ADS-B receiver says which aircraft
was where. A Raspberry Pi joins the two, announces unusual aircraft the mics hear on a Sonos
speaker, and publishes the heard flights and a 10-day forecast of overflights to a public site:
https://sappleyard.github.io/flight-passes/

**No audio is recorded or stored.** Each node reduces every second of sound to nine numbers
(overall loudness and seven octave bands) and discards the sound. One-second band levels
can't reproduce speech.

```
 Mic A ───────────────┐  ESP-NOW long-range radio (encrypted)
                      ▼
 Mic B ────────────► Bridge ESP32 ──USB──► Raspberry Pi ◄── RTL-SDR (ADS-B)
                      (relay only)          ├─ bridge-link: mic levels    ─┐
                                            ├─ adsb-logger: aircraft       ─┴► noise.db (SQLite)
                                            ├─ archive (nightly): finished days ─► Cloudflare R2
                                            ├─ announcer: model hears an aircraft ─► Sonos
                                            └─ publish (nightly): heard flights, forecast ─► GitHub Pages

 Laptop: copies the database, trains the detector, exports it to the announcer (ONNX)
```

## Folders

Grouped by where each part runs. `collection/`, `announcer/` and `website/` run on the Pi, and
each has its own `deploy.sh` that copies just that folder there, so training code never reaches
the Pi. `model/` and `analysis/` run on the laptop only.

```
collection/                 COLLECTING THE DATA (the boards and the Pi)
  esp32/
    flash.sh                builds and flashes a firmware; makes the radio keys on first use
    common/
      include/protocol.h    the packet format and the list of boards
      include/radio.h       the radio interface shared by both firmwares
      radio.c               ESP-NOW in long-range mode, encrypted peers only
    node/main/main.c        the node: measures the mic and sends a packet every second
    node/main/mic.c, mic.h  I2S capture, A-weighting, LAeq/LAmax and the octave bands
    bridge/main/main.c      the bridge: relays node packets to the Pi as JSON lines over USB
  pi/
    deploy.sh               copies this folder to the Pi and restarts the services
    setup/                  install script and the two systemd services
    aircraft_noise/
      config.py             every setting: ranges, the mics and their calibration offsets
      db.py                 the database schema
      bridge_link.py        service: mic levels from the bridge -> database
      adsb_logger.py        service: aircraft positions and passes -> database
      archive.py            nightly: finished days -> Cloudflare R2, then prunes the Pi
announcer/                  ANNOUNCING HEARD AIRCRAFT (the Pi)
  deploy.sh                 copies this folder to the Pi and restarts the service
  setup/                    install script and the systemd service
  requirements.txt          ONNX Runtime, SoCo, Piper
  models/                   the exported detector: NAME.onnx + NAME.json (threshold, scores)
  aircraft_announcer/
    config.py               every setting: model, quiet hours, gaps, volume, matching distances
    features.py             model input from the levels; training uses the same code
    detector.py             runs the model on each mic's latest 30 s
    flights.py              which aircraft was heard; route, airline and model lookups (cached)
    uniqueness.py           how unusual a heard aircraft is: decides what gets announced
    speech.py               builds the sentence and speaks it with Piper (offline)
    sonos.py                plays the clip on the Sonos, then restores what was playing
    __main__.py             the service loop: detect -> match -> look up -> score -> announce
website/                    THE PUBLIC SITE (built on the Pi, served by GitHub Pages)
  deploy.sh                 copies this folder to the Pi
  export.py                 passes -> data/passes.json: the only flight data that leaves the house
  publish.sh                nightly: export, forecast, then push the site to its Pages repo
  forecast/
    weather.py              Open-Meteo wind and weather, requested for Heathrow only
    model.py                runway-direction labels, the Markov chain and its EM fit, counts
    forecast.py             runs the model forward and writes data/outlook.json
  site/                     the two pages (Heard, Forecast), their scripts and style.css
model/                      THE AIRCRAFT DETECTOR (laptop only)
  database.py               copies the Pi's database, with archived days merged back in
  audibility.py             how audible each aircraft is from ADS-B alone; fits the label model
  dataset.py                labelled 30 s windows from the database copy
  train.py                  trains and compares the detectors; --cv, --export NAME, --data
dataset/                    THE PUBLISHED DATA (CC BY 4.0, no exact times or location)
  export_dataset.py         writes data/ from the database copy and the analysis caches
  test_privacy.py           fails if data/ could give away where the mics are
  data/                     training windows, CV scores, hourly levels and counts, daily results
analysis/                   THE REPORT'S FIGURES AND NUMBERS (laptop only)
  figures.py                runs every figure script, from dataset/ or the database
  noise_exposure.py         LAeq,16h, LAeq,8h and Lden by landing direction
  propagation_fit.py        the per-stream propagation fit
  forecast_backtest.py      the day-ahead backtest, refitted on past data only
  announcer_delay.py        how early detection fires and how soon speech follows
  *.py                      one script per figure, each with --local to replot its cache
```

The home location, the radio keys, the archive keys and every database stay out of the
repository.

## How it works

### Sensing (`collection/esp32/`)

Each node reads an INMP441 microphone over I2S at 16 kHz. Every second `mic.c` removes the DC
offset, applies an IEC 61672 A-weighting filter and computes LAeq (the energy average over the
second) and LAmax (the loudest of its eight 125 ms blocks). The unweighted signal also goes
through seven octave bands, 63 Hz to 4 kHz, each a second-order high-pass and low-pass pair.
Then the samples are discarded.

`main.c` sends one 44-byte packet a second (`protocol.h`): the nine levels, a sequence number
(gaps are lost packets), an uptime counter (going backwards means a restart) and a mic-fault
flag. `radio.c` uses ESP-NOW in long-range mode, with every link encrypted (AES-CCMP). The
bridge only accepts the boards listed in `protocol.h`, and forwards each packet to the Pi as a
JSON line over USB serial.

### Logging (`collection/pi/`)

Two systemd services write to one SQLite database in WAL mode, so reads never block writes.
Every row is timestamped on receipt by the Pi's clock, the key all the tables share.

- `bridge_link.py` reads the bridge's JSON lines into `levels`, and logs each mic's health
  (received, lost, restarts, fault seconds, signal strength) every 10 minutes.
- `adsb_logger.py` polls readsb's aircraft list once a second. It stores every position within
  60 km, and writes a `passes` row for each aircraft that comes within 5 km slant distance,
  once it has been outside 5 km for 60 s. `logger_coverage` records when the logger had fresh
  data, so "no aircraft" only counts while the receiver was running.

| Table | One row per |
|---|---|
| `levels` | mic per second: time, mic, sequence, uptime, fault flag, LAeq, LAmax, 7 bands, signal strength, calibration offset |
| `aircraft_positions` | aircraft position: time, ICAO address, callsign, position, altitudes, speed, track, distance |
| `passes` | aircraft within 5 km: first, last and closest time, closest slant and ground distance, altitude, speed, track |
| `logger_coverage` | period the ADS-B logger was running with fresh data |
| `archived` | day file in the archive: day, table, rows, bytes, MD5, upload and prune times |
| `meta` | fixed fact, such as the receiver location |

Each mic's calibration offset is set in `config.py` and stored with its readings, so
calibration changes need no reflash.

### Archive (`collection/pi/aircraft_noise/archive.py`)

The database grows about 67 MB a day. Each night `archive.py` uploads every finished UTC day to a
private Cloudflare R2 bucket, one gzipped CSV per table per day, and reads back each file's size
and MD5. Only a match is recorded in `archived`. Levels and positions older than 30 days are then
deleted from the Pi, an hour at a time, after their files are checked on R2 again. If an upload
fails nothing is deleted. `--restore` rebuilds a database from the archive alone, and
`model/database.py` merges pruned days back into the laptop's copy. `meta` is never uploaded.

### Training labels and the detector (`model/`)

Labels come from ADS-B, never from the window's own sound.

1. `audibility.py` reduces each track within 20 km to its closest approach and reads its rise:
   the peak 5 s LAeq around the moment its sound arrives (closest approach plus slant / 343 m/s)
   above the quiet level of the three minutes before. Each rise is ranked against the same
   statistic at random aircraft-free times, giving the track's audibility (an AUC). A
   fractional logistic regression then predicts audibility from distance, direction, emitter
   category and day or night, so any aircraft has an expected audibility from ADS-B alone.
2. `dataset.py` labels a 30 s window "aircraft" when a track with audibility of at least 0.8
   is arriving as it ends, and "no aircraft" when every aircraft within 20 km stays at or below
   0.6 for 45 s either side, none is within 3 km and the logger was running. Windows in between
   are left out.
3. `train.py` compares a loudness threshold, gradient-boosted trees and a 1D CNN on the same
   input: the nine levels over 30 s, each relative to its median over the previous 3 minutes.
   The data is cut into 15-minute blocks and split into 7 folds, so overlapping windows of one
   aircraft never sit on both sides of a split. `--cv` tests each fold in turn, and `--export`
   writes the CNN and its threshold to `announcer/models/` as ONNX.

`announcer/aircraft_announcer/features.py` is the one copy of the model-input code, used by
both training and the announcer. A model exported for different input is refused at start-up.

### Announcer (`announcer/`)

The announcer only reads the collection database, so a fault in it can't interrupt logging.
Every second `detector.py` runs the model on each mic's latest window. On a detection,
`flights.py` shifts each tracked aircraft forward by its sound's travel time and picks the
nearest one whose sound was arriving then (within 3 km by day, 8 km at night). It adds the route
and airline from the VRS standing data and the aircraft model from adsbdb, both cached.

`uniqueness.py` scores each heard flight. Each feature (airline, aircraft model, the airport
that isn't Heathrow, and the emitter category when the model is unknown) gets a rarity in bits
against the history of heard flights, weighted by recency with a 60-day half-life. A flight's
score is its rarest feature plus half of what a rare airline and model pair adds. It is ranked
among the last 14 days' heard flights. The top 3% are announced, along with every A380 and 747,
and nothing counts as unique until 500 aircraft have been heard.

`speech.py` builds a sentence with a lead-in ("The first Boeing seven four seven in two
weeks: ...") and synthesises it with Piper in about a second. `sonos.py` serves the clip over
HTTP and plays it with SoCo, then restores whatever was playing. Detection and speech run in
separate threads. Nothing is announced 20:00–09:00, each aircraft at most once per pass, and
announcements are at least 30 s apart. Every heard aircraft is logged in `announcer.db` with
its score and why it was or wasn't spoken.

### Forecast (`website/forecast/`)

Daily counts are bimodal: about 650 passes when Heathrow lands westerly and about 40 when it
lands easterly. So the forecast is mainly a forecast of landing direction.

- `model.py` labels each daytime hour westerly (10 or more westbound passes), easterly (2 or
  fewer) or unknown. Direction follows a two-state Markov chain whose hourly chance of switching
  is a logistic function of the tailwind on runway 27, averaged over the next 6 hours. The chain
  is fitted by expectation–maximisation, with Gaussian priors from Heathrow's published rule.
  Expected counts are the mean passes in each hour of the day for each direction.
- `weather.py` fetches Heathrow's past wind (for fitting), the ECMWF ensemble forecast and the
  deterministic forecast from Open-Meteo.
- `forecast.py` runs the chain 4,000 times over 10 days, each run on one of the 51 ensemble
  members with its own draw of the fitted parameters. Each simulated day is westerly, easterly or
  a switch day. The published count is the median of the most likely kind, and the confidence is
  that kind's share of the runs. It also carries over each past day's forecast as `history`.

### Website (`website/`)

A static site, so nothing on the Pi is open to the internet. Each night `publish.sh` runs
`export.py` and `forecast.py` into a clone of the site's repository and pushes it to GitHub Pages.

`export.py` writes only the date, the **hour**, callsign, airline, route, aircraft, type and
whether the flight was heard. It never writes distances, altitudes, speeds, positions or exact
times, publishes complete days only, and sorts rows within an hour by callsign, not time.
Flight tracks are public, so finer detail could help someone find the house.

- **Heard page** (`index.html`, `passes.js`): heard flights against every pass within 5 km, daily
  totals, the most-heard airlines, aircraft and routes, a searchable flight log, and daily
  highlights of the most unusual flights.
- **Forecast page** (`outlook.html`, `outlook.js`): the 10-day outlook, and each past day's
  forecast against the measured passes. A day's accuracy is the smaller count as a share of the
  larger, and a day is correct at 75% or better (`CORRECT` in `outlook.js`). The page shows the
  share of correct days, the mean accuracy, and the accuracy to confidence ratio.
