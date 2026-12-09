# Dataset

The data behind the report, with no exact times and nothing that gives away where the mics are.
`export_dataset.py` writes it from the private database and `test_privacy.py` checks it.

All times are UTC unless a column says local (Europe/London). The data were collected from
22 October to 18 November 2026. Levels are calibrated dB(A), or dB for the octave bands.
Mics are called A and B. Mic A has no levels after 14 November.

## Files in `data/`

### `windows.npz`: the labelled training windows

157,780 windows of 30 seconds (42,769 aircraft, 115,011 no aircraft), from 22 October to
5 November. Each window is labelled from ADS-B. Load with `numpy.load`.

| Array | Shape | Meaning |
|---|---|---|
| `x` | N x 9 x 30 | per-second levels, dB above the background: LAeq, LAmax, then 63 Hz to 4 kHz octave bands |
| `y` | N | 1 aircraft, 0 none |
| `mic` | N | index into `mic_names` |
| `heli` | N | 1 if the aircraft was a helicopter |
| `pass_id` | N | the pass a window belongs to, -1 for no aircraft, renumbered at random |
| `slant` | N | km at closest approach, as the middle of the bin 0-1, 1-1.2, 1.2-2, 2-5 or 5-20, NaN for no aircraft |
| `audibility` | N | the label model's chance the pass was audible |
| `hour` | N | UTC hour of day, 0 to 23 |
| `chunk` | N | the 15-minute chunk a window is in, renumbered at random |
| `kind` | N | the chunk's kind: 0 to 2 quiet, some or busy by day, 3 to 5 the same at night |
| `fold` | N | cross-validation fold, 0 to 6 |
| `guarded` | N x 7 | dropped by the guards when fold k is the test fold |
| `channels`, `mic_names` | | names |

Chunks are stored in random order and windows within a chunk in time order. There are no dates
or times, so the order of the chunks cannot be recovered.

### `detector_cv.npz`: cross-validation scores

In the same order as `windows.npz`. `fold_of` is the fold a window was tested in, the
`*_score` arrays are each detector's test score and the `*_thr` arrays the threshold chosen
on each fold's validation set.

### `hourly.csv`: one row per UTC hour, 22 October 22:00 to 18 November 23:00

| Column | Meaning |
|---|---|
| `hour_utc` | start of the hour |
| `passes` | ADS-B passes logged that hour |
| `westbound` | of those, heading 225 to 315 degrees (westerly arrivals) |
| `helicopters` | of those, helicopters |
| `direction` | landing direction label: west, east or unknown (night hours, or between the cut-offs) |
| `logger_coverage` | share of the hour the logger was running |
| `laeq_a`, `laeq_b` | LAeq over the hour for mic A and B, dB(A), blank with no data |
| `seconds_a`, `seconds_b` | seconds of levels behind each LAeq |

### `backtest.csv`: the forecast backtest, one row per day, 25 October to 17 November

`actual` passes, the forecast's `mean`, 10th and 90th percentiles (`p10`, `p90`), the
`persistence` baseline (the count two days before) and whether the day had a `switch` of
landing direction.

### `announcements.csv`: the announcer, one row per local day, 3 to 18 November

Heard passes, those outside quiet hours (20:00 to 09:00 local) and those announced, split into
rare aircraft and A380 or 747. The first and last days are partial.

### `health.json`

`hours`: per mic, `[hour start, packets received, packets lost]`. `restarts`: node restarts
as `[mic, unix time]`. `coverage`: the logger's running spans as `[start, end]`.

### `switching.json`

The fitted switching curve: `params` and `cov` for each direction (0 west, 1 east), the `prior`,
and for each pair of labelled hours in a row, the direction before and after (`from`, `to`) and
the mean tailwind over the next six hours (`tail`, knots). `hours` and `labelled` count all hours
and the labelled ones.

## Privacy

No coordinates, altitudes or distances other than the binned slant above. No callsigns, aircraft
or exact times: windows carry only the hour of day, and every other file is per hour or per day.
Per-second levels with exact times could be matched against public ADS-B history to find the
mics, so they are not published. The raw aircraft positions are not published.

    python3 dataset/test_privacy.py

## Licence

The files in `data/` are under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
