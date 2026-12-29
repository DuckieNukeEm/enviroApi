# Understanding the readings

```{warning}
**This is not a safety device.** It can't tell you that air is safe to breathe, and it doesn't detect fire or carbon monoxide reliably. Use certified smoke, gas and carbon monoxide alarms. If you smell gas or feel unwell, leave the building and call for help, whatever the readings say.
```

These are inexpensive sensors that haven't been calibrated. They're good at showing **change**, such as a room getting more humid. Treat exact numbers as approximate, and don't use them for medical decisions.

## At a glance

| Name | Measures | Unit | Trust it for |
|---|---|---|---|
| `temperature` | Air temperature | °C (`C`) | Trends. Check the corrected value against a thermometer |
| `humidity` | Water in the air | % | Trends, and rough levels once corrected |
| `dew_point` | When water condenses | °C (`C`) | Rough levels |
| `pressure` | Air pressure | hPa | Levels and trends |
| `light` | Brightness | `Lux` | Levels and trends |
| `pm1`, `pm2.5`, `pm10` | Particles in the air | µg/m³ (`ug/m3`) | Trends and rough levels |
| `nh3`, `oxi`, `redux` | Gases | kΩ (`kOhms`) | Trends only |
| `co2`, `voc` | Estimated air quality | `ppm`, `ppb` | Trends only |
| `noise` | How loud it is | `dBA` | Trends and rough levels |
| `cpu` | The Pi's processor | °C (`C`) | Levels and trends |

## Temperature

**What it measures:** the air around the Enviro+. `raw` is what the sensor reports. `cpu_corrected`, and the temperature in `/climate`, subtract an estimate of the heat from the Pi.

**Typical:** 18 to 25°C indoors.

**What makes it wrong:** the sensor sits just above the Pi, which warms it, so `raw` reads high. The correction is a guess, and can overshoot. For example, on one Pi a raw 22.7°C became 13.0°C, with the processor at 44.5°C. Sunlight, a case or a nearby heater also affect it.

**Check yours:** put a thermometer you trust beside the Pi for an hour, then compare it with `/temperature`. If the corrected value is wrong:

- Moving the Enviro+ away from the Pi with a ribbon or extension cable helps most. Then use `raw`, as there's little heat to correct for.
- Or change `cpu_factor`, which is 2.25, in `adjust_temperature` in `src/enviroApi/math/__init__.py`, and run `./setup.sh` again. A bigger number corrects less. The right number is (cpu − raw) ÷ (raw − real temperature).

This also changes the corrected humidity.

**When to be concerned:** the World Health Organization recommends keeping homes at [18°C or more](https://www.ncbi.nlm.nih.gov/books/NBK535294/) in cold seasons, and warmer for older people, children and people with long-term illnesses. Confirm with a real thermometer first.

## Humidity

**What it measures:** how much water is in the air, compared with the most it can hold at that temperature.

**Typical:** 30 to 60% indoors.

**What makes it wrong:** `/humidity` reads low because the Pi's heat warms the air at the sensor. `/climate` corrects this, but is only as good as the temperature correction.

**High:** the US Environmental Protection Agency advises staying [below 60%, ideally 30 to 50%](https://www.epa.gov/mold/mold-course-chapter-2), to prevent mould. If it's often higher, look for damp, and use ventilation or a dehumidifier.

**Low:** dry air can irritate skin, eyes and throat.

## Dew point

**What it measures:** the temperature at which water starts to condense from the air. It's calculated, not measured directly.

**What it tells you:** a window or wall colder than the dew point gets wet. If the dew point is close to the temperature of your walls, there's a risk of condensation and mould.

## Pressure

**What it measures:** the weight of the air above you.

**Typical:** `sea_level_pressure` is usually between 980 and 1040 hPa. `/pressure` is lower the higher you are, by about 12 hPa for each 100 metres.

**What it tells you:** the change matters more than the number. A steady fall over several hours often comes before wind and rain, and a rise often means settled weather.

**What makes it wrong:** `/pressure` won't match a weather report unless you're at sea level. `sea_level_pressure` needs the right [altitude](options.md#all-options). Pressure at normal levels isn't a health concern.

## Light

**What it measures:** the brightness at the sensor, not of the whole room.

**Typical:**

| Lux | Like |
|---|---|
| Below 1 | A dark room at night |
| 50 to 300 | A living room in the evening |
| 300 to 500 | A well-lit office |
| Over 10,000 | Outdoors in daylight |

**What makes it wrong:** covers, shadows and the sensor's direction. Very bright sunlight can be beyond what it can measure. There's no level to be concerned about.

## Particles

**What it measures:** tiny specks of dust, smoke and pollen, grouped by size. The numbers in the names are in micrometres. A human hair is about 70.

| Name | Includes particles up to | Examples |
|---|---|---|
| `pm1` | 1 µm | Smoke, exhaust fumes |
| `pm2.5` | 2.5 µm | The above, and cooking fumes |
| `pm10` | 10 µm | The above, and dust and pollen |

Each includes the smaller ones. **PM2.5 matters most**, as it can reach deep into the lungs.

**Typical:** below 10 µg/m³ in clean air. Frying food or a candle can briefly raise it above 100.

**When to be concerned:** the [World Health Organization's guidelines](https://www.ncbi.nlm.nih.gov/books/NBK574591/) are averages:

| | Over 24 hours | Over a year |
|---|---|---|
| PM2.5 | 15 µg/m³ | 5 µg/m³ |
| PM10 | 45 µg/m³ | 15 µg/m³ |

One high reading doesn't mean a guideline is broken. Average a day of [saved readings](using-the-api.md#get-history) to compare. If levels stay high, find the source and ventilate. If the source is outdoors, such as wildfire smoke, keep windows closed and follow local advice.

**What makes it wrong:** [humid air can make it read high](https://amt.copernicus.org/articles/14/4617/2021/), because water collects on the particles. How far off it is also depends on the kind of particle. Dust builds up inside over time.

## Gas

**What it measures:** the electrical resistance of three materials that react to gases, in thousands of ohms. **It doesn't tell you which gas is present, or how much.**

| Name | Reacts to | With more gas, it usually |
|---|---|---|
| `redux` | Reducing gases, such as carbon monoxide and alcohol vapour | Falls |
| `oxi` | Oxidising gases, such as nitrogen dioxide | Rises |
| `nh3` | Ammonia, and other gases | Falls |

**Typical:** there's no normal value, as every sensor differs. Learn yours by saving readings for several days, then look for sudden changes.

**What makes it wrong:**

- It needs its heater on for 6000 seconds first. Ignore readings until `warm` is `true`. A new sensor can keep drifting for days.
- Temperature and humidity change it, even with no gas.
- Cooking, cleaning products, perfume and paint all affect it.

**When to be concerned:** never rely on it for this. **It can't replace a carbon monoxide or gas alarm.** An unexplained change is a reason to ventilate, not a measurement of danger. No change doesn't mean the air is safe.

## eCO2 and TVOC

These need an SGP30, which isn't part of the Enviro+.

**What they measure:**

- `voc` is the total of vapours from things like paint, cleaning products and people, in parts per billion.
- `co2` is **not a measurement of carbon dioxide**. It's [estimated from hydrogen](https://learn.adafruit.com/adafruit-sgp30-gas-tvoc-eco2-mox-sensor/overview), assuming people are the main source. Its proper name is eCO2, for "equivalent".

**Typical:** `co2` starts at 400 ppm, about the same as outdoor air. It rises in an occupied, closed room.

**What makes it wrong:** it always reads 400 ppm and 0 ppb for about 15 seconds after starting. Alcohol, cooking and cleaning products raise `co2` even when there's no extra carbon dioxide. The sensor is designed to be read every second to learn what clean air is, and enviroApi reads it less often, so expect it to drift.

**When to be concerned:** a steady rise suggests that a room needs fresh air. For real CO2 levels, use a sensor that measures CO2 directly (called NDIR or photoacoustic).

## Noise

**What it measures:** how loud the room sounds to a person, as one number. The microphone listens for half a second and works out the overall loudness. Sound isn't recorded.

**The unit, dBA:** decibels, adjusted for human hearing. Our ears are less sensitive to very low and very high sounds, so those count for less. Every 10 dBA up sounds roughly twice as loud.

**Typical:**

| dBA | Like |
|---|---|
| 30 | A whisper, or a quiet bedroom |
| 40 to 50 | A quiet room or office |
| 60 | Normal conversation |
| 70 | A vacuum cleaner |
| 85 and above | Loud machinery. You have to raise your voice to be heard |

**What makes it wrong:**

- It isn't calibrated, and could be off by several dB. To correct it, compare it with a sound meter or a phone app in a steady noise, then put the difference in `noise_offset` in [config.json](options.md#configjson). If the meter says 50 and `/noise` says 46, use `4`.
- The microphone has a little noise of its own, so very quiet rooms can read too high.
- A case, a fan (including the particle sensor's) or wind on the microphone changes it.
- Each reading is a moment. Saved once a minute, it misses short sounds in between.

**When to be concerned:** loud noise for a long time can damage hearing for good. The US workplace safety institute, NIOSH, recommends [no more than 85 dBA over 8 hours](https://www.cdc.gov/niosh/bulletin/2016/noise.html), and halving the time for every 3 dBA more. For everyday life, the US Environmental Protection Agency identified an average of 70 dB over 24 hours. Don't rely on these readings to decide whether you need hearing protection: if you have to shout to be heard, you do.

## CPU

**What it measures:** the temperature of the Pi's processor, not the room.

**Typical:** 40 to 65°C.

**When to be concerned:** Pis slow themselves down to stay cool from about 80°C. If yours is often above 70°C, give it more air or a heatsink. A hotter processor also makes the temperature reading less accurate.
