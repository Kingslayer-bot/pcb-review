# PCB 设计审查

[English](README.md) · [196 条审查规则](references/rules.json) · [AI 使用说明](SKILL.md)

想知道哪段线太窄、哪两个网络靠得太近，或去耦电容离供电脚有多远？可以直接运行 Python 脚本。需要整板审查时，让 AI 结合原理图、器件资料和测试记录，继续检查回流、供电、采样、保护和散热。

## 从放置第一个器件开始用规则

> 使用 $pcb-review 指导画板。先读取工程设置，按全部 196 条规则确定布局和布线约束。每次改动后检查相关网络。交付前逐项核对，单列后续实测任务。

```sh
python -B scripts/layout.py
python -B scripts/layout.py board.epcb2 --out facts
```

第一条列出所有画板动作。第二条直接读取工程，无需手填限值。嘉立创板配合 Shapely 2.x 可提取更多几何信息。KiCad 自动查找同名项目设置。AI 依据[计算结果](references/layout.md)完成判断，用 `--finish` 核对规则覆盖情况。

## 先选输入文件

| 设计工具 | 输入及检查范围 |
|---|---|
| KiCad | 直接读取 `.kicad_pcb`。检查直线宽度，以及直线和普通通孔之间的同层异网间距。已用 KiCad 9 示例板验证。 |
| 嘉立创 EDA 专业版 | 用 `.epcb2` 检查线宽、间距和支持的封装引脚距离。多板几何检查可传入 `.eprj3` 或工程目录。 |
| Altium Designer 等其他工具 | 将导出数据整理成[走线表](examples/tracks.csv)或[焊盘表](examples/pads.csv)。暂不直接读取 `.PcbDoc`。 |

## 第一次使用

准备 Python 3.10 或更新版本。下面的示例无需安装第三方库。Windows 可将 `python` 换成 `py -3`。

```sh
git clone https://github.com/Kingslayer-bot/pcb-review.git
cd pcb-review
python -B scripts/review.py examples/tracks.csv --width 6mil --gap 0.1524mm --source demo --out demo
```

示例中有一段 **5 mil 的走线**和一处 **4 mil 的间距**，均低于 6 mil。程序检查了 2 条规则，其余 194 条显示为未检查。终端输出 JSON 汇总，详细结果保存在两个表中。

- `demo/审查表.csv` 按规则列出要求、结果、依据和建议。
- `demo/问题明细.csv` 按位置列出层、网络、对象、实际值和下限。

再次运行时换一个新的输出目录，原报告会保留。

## 检查自己的板

```sh
python -B scripts/review.py board.kicad_pcb --width 0.15mm --gap 0.20mm --source "板厂工艺单 B 版" --out check-b
```

把文件名、线宽下限、间距下限和来源换成自己的数据。每次运行只用一组下限。不同网络或板层的具体要求，以及圆弧、焊盘、铺铜和制板工艺，仍须在设计软件中执行完整 DRC。嘉立创双层或四层单板可安装 Shapely 2.x 后追加 `--extended`，筛查焊盘、填充和铺铜。

### 哪颗去耦电容离供电脚最近？

```sh
python -B scripts/decoupling.py examples/pads.csv --chip U1 --pin 8 --ground 4
```

程序找到了距离 1.5 mm 的 C1。C3 更近，但返回网络不同，所以不参与排序。这里测量的是焊盘中心距，实际走线长度另查。只有资料明确规定中心距上限时才追加类似 `--cap C1 --limit 2mm --source "示例"` 的参数。KiCad 用户请为这项检查提供焊盘表。

## 交给 AI 审查

将整个 `pcb-review` 文件夹放进 AI 工具的技能目录。在支持 `SKILL.md` 的工具中，可以这样提问。

> 使用 $pcb-review 对这块板做制板前审查。先查看板厂要求，再列出每个问题的网络、位置、实际值、限值和修改建议。缺少证据的项目和需要取舍的方案分开列。

整板审查建议附上原理图、叠层表、器件资料及测试记录。[输入说明](references/inputs.md)介绍了如何添加人工记录和测量数据。几何检查通过只说明所查尺寸满足要求，电气性能和上电安全须另外验证。

[MIT 许可证](LICENSE)
