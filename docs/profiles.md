# Analysis profiles

A profile is a set of shortcuts for one vehicle system. Each of its tools names the channels it needs, draws
them and may calculate a difference or a ratio. Everything a tool does can also be done by hand, and the
rest of the program does not depend on the profiles.

## How a channel is found

A channel is suggested only if all of these are true:

1. Its whole name is one that is known for the measurement. Capital letters, punctuation, component codes
   such as (G62), abbreviations such as "Temp." and a normal range such as "790-870" at the end do not matter. Part of a name is not enough: "Engine Speed
   (specified)" is not the engine speed.
2. Its unit fits the measurement. If the log gives no unit, the channel is offered but not suggested.
3. It is the only such channel, or the only one in the same group as the other channels of the tool. Otherwise
   the user chooses.

States, such as a gear, have no unit, so they are found by name alone. A channel with a wrong unit is never
offered. Units are not converted.

## Where the names come from

| Source | Used for |
|---|---|
| Genuine logs | instrument cluster, boost of a 1.9 TDI engine |
| Label files of a VCDS installation, read for the names of fields only | most names |
| [VCDS notes of ECUxPlot](https://github.com/nyetlabs/ecuxplot/blob/master/docs/VCDS-parsing.md) | German boost and engine speed |

No name was found for these, so the user always chooses the channel: flap position, filter differential
pressure, a second soot mass and the state of the regeneration.

## What has been tested

The instrument cluster and the boost and temperatures of the engine have been tested with genuine logs. The rest have been tested with logs
made for the purpose, so they may not recognise what a real controller sends. When a genuine log has a name
that is missing, add it to `app/profiles/profiles.py` and to `tests/test_profiles.py`.
