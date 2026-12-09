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
