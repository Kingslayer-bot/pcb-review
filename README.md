# PCB Review

[简体中文](README.zh-CN.md) · [Rule catalog](references/rules.json) · [Skill instructions](SKILL.md)

Find narrow traces, tight clearances and misplaced bypass capacitors before your next board revision. Use the Python checks on their own or give an AI assistant the 196 review rules to examine layout, power, signal integrity, protection, testing and thermal design.

## Design with the rules from the first placement

Ask the assistant to apply all 196 rules before routing. It should read the project, map the current paths, reserve probe access, and recheck affected nets after each change. The layout workflow separates design decisions from later measurements.

```sh
python -B scripts/layout.py
python -B scripts/layout.py board.epcb2 --out facts
```

The first command lists every design obligation. The second extracts board settings and geometry without asking for limits. EasyEDA Pro boards get additional placement and routing measurements when Shapely 2.x is available. KiCad reads adjacent project settings when present. See [scope and evidence](references/layout.md). The assistant records design decisions and checks coverage with `--finish`.

## What can I open?

| Input | What you can check |
|---|---|
| KiCad `.kicad_pcb` | Straight track widths and clearance between different nets on straight tracks and ordinary through vias. Tested with a KiCad 9 board. |
| EasyEDA Pro `.epcb2` | Track and via checks, plus pin-to-capacitor distances on supported footprints. Pass an `.eprj3` file or project folder for multi-board geometry checks. |
| Other tools, including Altium Designer | Convert exported data to the [track](examples/tracks.csv) or [pad](examples/pads.csv) CSV format. Native `.PcbDoc` files are unsupported. |

## Try it in a terminal

Use Python 3.10+ from the repository root. The following commands use only the standard library. On Windows, substitute `py -3` for `python` if needed.

```sh
git clone https://github.com/Kingslayer-bot/pcb-review.git
cd pcb-review
python -B scripts/review.py examples/tracks.csv --width 6mil --gap 0.1524mm --source demo --out demo
```

Look for a **5 mil trace** and a **4 mil gap**. The two findings belong to two rules. The other 194 rules were not run. The command prints a JSON summary and writes two UTF-8 CSV files.

- `demo/审查表.csv` lists each rule, result, evidence and recommendation.
- `demo/问题明细.csv` identifies the layer, nets, objects, measured value and limit for each geometry finding.

Use a new output folder for each run. Results use labels such as 通过 (pass), 不通过 (fail), 待确认 (needs evidence) and 未检查 (not checked).

## Check a board

```sh
python -B scripts/review.py board.kicad_pcb --width 0.15mm --gap 0.20mm --source "fab drawing rev B" --out check-b
```

Replace the filename, limits and source with your own. One pair of limits applies to every layer and net in a run. Keep your CAD tool’s DRC for net classes, arcs, pads, zones and fabrication rules. For EasyEDA Pro only, Shapely 2.x enables `--extended` screening of pads, fills and pours on two- and four-layer boards.

### Which capacitor is closest to a supply pin?

```sh
python -B scripts/decoupling.py examples/pads.csv --chip U1 --pin 8 --ground 4
```

C1 is 1.5 mm away. C3 is closer but uses a different return net. The distance is measured between pad centers. Check the routed path separately. Use `--cap C1 --limit 2mm --source "example"` only for a specified center-distance limit. For KiCad, supply a pad CSV for this check.

## Use as an AI skill

Place the entire `pcb-review` directory in your assistant’s skills folder. In a tool that supports `SKILL.md`, try this prompt:

> Use $pcb-review to inspect this board before fabrication. Read the fab limits first. For each issue give the net, location, measured value, limit and a proposed fix. Separate missing evidence from design trade-offs.

For a broader review, provide the schematic, stackup, component data and test records. [Input formats](references/inputs.md) cover manual findings and measurement checks. The catalog is a review guide. A geometry pass alone cannot establish electrical performance or safe operation.

[MIT license](LICENSE)
