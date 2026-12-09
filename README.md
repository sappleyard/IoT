# IoT

**Website:** https://sappleyard.github.io/flight-passes/

**Video:** https://www.youtube.com/watch?v=810PjTzb_ow

| Project | What it does |
|---|---|
| [Aircraft-Noise/](Aircraft-Noise/) | Measures how loud aircraft are at home: two ESP32 microphone nodes and a Raspberry Pi with an ADS-B receiver, the analysis and the aircraft classifier trained on the data, and an announcer that announces unusual aircraft the mics hear on the Sonos, and a public site of heard flights with a 10-day pass forecast. No audio is ever recorded. |

The website's code is in [Aircraft-Noise/website/](Aircraft-Noise/website/). The Pi builds the site
from it every day and pushes only the finished pages and their data to
[sappleyard/flight-passes](https://github.com/sappleyard/flight-passes), the repository GitHub Pages
serves the site from.

## Data

[Aircraft-Noise/dataset/](Aircraft-Noise/dataset/) holds the data behind the report under
CC BY 4.0: the 157,780 labelled training windows (nine levels over 30 s, no timestamps), the
detectors' cross-validation scores, hourly levels, pass counts and landing direction from 22
October to 18 November 2026, and the daily forecast backtest and announcement counts. Its README
lists every column. Exact times, coordinates and distances are left out, because per-second
levels with times could be matched against public ADS-B history to find the mics.

## Reproducing the results

Python 3 with numpy, matplotlib, scikit-learn and PyTorch.

```
python3 Aircraft-Noise/dataset/test_privacy.py                      # check the published data
python3 Aircraft-Noise/analysis/figures.py --source dataset         # the figures and their numbers
python3 Aircraft-Noise/model/train.py --cv --data Aircraft-Noise/dataset/data/windows.npz
```

`figures.py --source dataset` redraws the forecast backtest, deployment health, detector
performance, announcement load, switching curve and noise exposure figures. The example events,
the propagation fit and a fresh run of the backtest need the private database
(`--source db`), which holds the home location.
