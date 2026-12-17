# FRB Lab · 快速射电暴模拟器

**[在 Thinking Park 在线体验 ↗](https://thinking-park.pages.dev/static/frb-lab/)** · [English](README.md) · [实测数据来源](docs/observations.md)

你可以从一次爆发的本征形态出发，调节色散、散射、闪烁和接收机噪声，对照消色散前后的动态谱，也可以查看真实观测及其拟合残差。

## 修改与自动发布

在 `main` 分支修改源文件，提交并推送。无需手动复制网页到博客。

| 修改内容 | 文件 |
| --- | --- |
| 页面、样式、交互与翻译 | `web/index.html`、`web/style.css`、`web/app.js`、`web/locale.js` |
| 浏览器物理计算和绘图 | `web/physics.js`、`web/modulation.js`、`web/plots.js` |
| 模板和 Python 模型 | `src/morphologies.py` 和 `src/` 下的模型模块 |
| 中英文讲义 | `原理与参数.md`、`web/guide-source.en.html` |

[GitHub Actions](https://github.com/AstroHyne/FRB-Lab/actions/workflows/publish.yml) 自动生成模板、讲义和离线网页，测试通过后更新 [site 分支](https://github.com/AstroHyne/FRB-Lab/tree/site)。`REVISION` 记录对应的 main 提交。构建失败时保留上一次成功版本。Thinking Park 读取该分支的网页，缓存刷新可能需要几分钟。已经打开的网页需要刷新。

本地可直接打开 `web/index.html` 预览。若更新了模板或讲义，按[构建说明](README.md#rebuilding-the-offline-page)重新生成。根目录的 `FRB-Lab.html` 是本地生成文件。直接修改它不会发布。

## 离线使用

下载并用浏览器打开 [FRB-Lab.html](https://github.com/AstroHyne/FRB-Lab/blob/site/FRB-Lab.html)，可以离线调节参数、查看消色散前后的动态谱，不需要安装 Python。网页默认使用英文，点击顶部的“中文”即可切换，当前参数和选中的观测样本都会保留。先选“三级下漂”，点击“DM 联动”切换为独立模式，将消色散 DM 从 80 调成 75 pc cm⁻³。此时输入值仍为 80。点击“DM 独立”恢复联动，检查正确消色散后分量的内禀漂移。

## 交互模拟

安装 Playwright 后，可在项目根目录运行 `node tests/browser_ui.cjs`，离线检查控件、双语切换、图表、观测筛选和导出。默认使用 Playwright 的 Chromium，也可用环境变量 `CHROME_BIN` 指定本机浏览器的可执行文件。

“形态图鉴”按单分量和多分量列出 16 个模板。网页讲义和可编辑的[原理与参数](原理与参数.md)依次讲解本征形态、传播效应、接收机采样与消色散。随机生成功能没有按天体物理种群分布抽样。

“观测对照”使用来自四台望远镜的 23 组已消色散数据。每组实测数据先逐频道扣除基线，再除以整幅图的实测峰值。拟合图和残差沿用同一尺度，三者均无量纲。低于基线的实测值可以为负。仅凭这些处理后的数据无法还原接收机的原始采样计数。详见[数据来源、预处理、拟合和再分发说明](docs/observations.md)。23 次实测爆发和八个扩展预设都没有加入论文的 1,760 次注入。

| 可以调节什么 | 如何观察效果 |
| --- | --- |
| 输入 DM 和消色散 DM | 联动时调哪一个都会同步，两幅图一起重算。切到独立模式后可分别调节。恢复联动时采用输入 DM。 |
| 信号设置 | 脉宽用 ms，高斯谱宽用 MHz。若各分量宽度不同，调节第一个分量，其余分量按原比例同步变化。分量间的时间间隔和相对权重保持不变。 |
| 频谱形态 | 选择高斯、幂律或两者相乘。高斯谱的 α 调到非零时，自动切换为高斯 × 幂律。在“脉冲窗内频谱”中观察各频道平均计数的变化。 |
| 传播效应 | 散射时标取在 1500 MHz，闪烁调制深度为 0 时关闭闪烁。调节传播参数会保留模板名称和本征形态。 |
| 接收机噪声 | 闪烁之后、量化之前，每个时频格独立加入均值为 0 的高斯噪声，各频道共用同一标准差 σ。参数和网格相同时，相同种子可复现噪声和闪烁图样。 |
| 观测网格 | 默认展开，采用 256 个频道和自动时间采样。可调整频带、频道数与采样间隔。 |

**模拟器的信号、基线和噪声统一用计数（counts）表示。** 时间、频率和 DM 仍有各自的物理单位。模型没有绝对流量定标，不能指定或推断以 Jy 为单位的流量密度。默认采用 8 位采样，模板系数 A 为 128 counts，基线 B 为 32 counts，量化前噪声标准差 σ 为 4 counts，三者均可调。A 乘以整个本征模板，实际峰值还取决于谱形、分量叠加、传播效应和采样时刻。例如，若某个采样点的模板值恰为 1，且关闭传播效应和噪声，按默认的 A 和 B 记录的就是 32 + 128 = 160 counts。

“消色散时间轮廓”和“脉冲窗内频谱”都扣除原始记录两端预留背景区内所有时频格的平均计数。动态谱和原始 CSV 保留基线。两条曲线的纵轴单位均为 counts，虚线表示单高斯拟合，阴影表示半高全宽。

时间轮廓逐时刻对消色散后的全部频道取平均。时间拟合的两个半高点之间是所有频道共用的脉冲窗。逐频道对窗内采样点取平均得到频谱。拟合谱宽是频谱拟合的两个半高点之差，网页按输入 DM 估算这两个频率间的色散时延。若谱宽未分辨或半高点超出频带，两项都显示“—”。漂移、多峰和散射会改变窗内频谱，测得的谱宽可能与分量的本征高斯谱宽不同。

网页可选择 **1、2、4、8、16、32 位**无符号整数计数。位数为 $b$ 时，最大计数 $M=2^b-1$。改变位数时，A、B 和 σ 同乘新旧 M 的比值，保持各自占满量程的比例。每个采样点先将传播后的信号乘以闪烁增益，再加基线和噪声，得到 $x$。原始计数为 $\lfloor\min(M,\max(0,x))+0.5\rfloor$。消色散采用线性插值，插值与频道平均均可产生小数计数。两图共用色标，灰色表示缺测。

CSV 只导出消色散前的完整原始整数计数，首列为频率（MHz），首行为时间（ms）。PNG 保存对比图。YAML 供 `load_config` 读取源模型参数、网格和试探 DM。要复现闪烁、噪声及量化结果，请导出完整 JSON 场景，在项目根目录运行以下命令。

```bash
python examples/render_scene.py frb-scene.json --output outputs/scene.npz
```

新版 `frb-studio-3` 将 A、B 和 σ 分别保存为 `signal.amplitude`、`display.baseline_counts` 和 `display.noise_counts`。回放文件中的 `raw` 保存无符号整数计数，`dedispersed` 保存插值后的浮点计数，越界记为 NaN。两个数组均按**频率 × 时间**排列，保留完整时间轴。文件还包含频率轴、闪烁增益及完整场景。旧版 `frb-studio-1` 和 `frb-studio-2` 仍按各自的算法回放。下方的浮点注入示例使用**时间 × 频率**数组。

网页使用采样格中心值。科学注入请使用原生网格积分，并核验时间覆盖和积分阶数。以下三个步骤都能在普通 CPU 上完成，无需 FAST 观测文件、DRAFTS 或模型权重。

![八类 FRB 模板在扣除冷等离子体色散延迟后的动态谱](docs/templates.png)

## 1. 先看信号是否符合物理预期

各面板用同一色标。横轴以第一分量在 1500 MHz 处的散射前到达时刻为零点，只扣除了 DM 产生的延迟。为了显示，图中每四个频道取一个，并沿时间插值。数值验证使用原生网格。

| 模板 | 控制的参数 | 图上应该看到的特征 |
| --- | --- | --- |
| P01 | 中心 1250 MHz，频谱半高全宽 50 MHz | 单个窄带脉冲，作为参照 |
| P02、P03 | 中心分别移到 1125、1375 MHz | 亮斑沿频率轴下移、上移 |
| P04 | 频谱半高全宽增至 150 MHz | 亮斑在频率方向变宽 |
| P05 | 频谱指数为零 | 覆盖整个频带 |
| P06 | 1250 MHz 处散射时标为 3 ms | 拖尾向右延伸，峰值降低，积分与 P01 基本相同 |
| P07 | 漂移率为 −20 MHz/ms | 在 1250 MHz 附近延迟 12.5 ms，低频更晚到达 |
| P08 | 第二分量延迟 4 ms，相对振幅 0.7 | 两个分量在时间方向分开 |

这八个预设都用 DM = 500 pc cm⁻³、分量本征半高全宽 2 ms。生成器本身可以改变这些参数。论文的完备性测量只覆盖此次实验采用的参数。

## 2. 做一次可复查的浮点注入

在这个文件夹中打开终端。下面以 macOS 和 Python 3.12 为例。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python examples/inject_demo.py --family P07 --rho 10 --output outputs/p07.npz
```

示例用随机种子 2026 生成高斯噪声背景。为了快速运行，只取中心附近连续 64 个频道，保留原生频道宽度和时间采样。再次保存请换一个文件名。省略 `--output` 时只打印诊断。

| 重点检查 | 含义 | 本次 P07 示例 |
| --- | --- | --- |
| `target_snr` | 指定的输入模板强度 ρ | 10 |
| `ingress_snr` | 浮点相加后，实际增量在目标模板上的加权投影 | 约 10.00000084 |
| `max_abs_ingress_error` | 每个像元实际增量与预期增量的最大绝对差 | 约 7.69 × 10⁻⁶ 个数字单位 |
| `delivery_ok` | 投影相对误差和像元绝对误差是否均小于 10⁻⁴ | true |

`delivery_ok` 只检验信号是否正确加进数组。判断 DRAFTS 是否找回这个 FRB，还要运行搜索并将候选与注入轨迹匹配。ρ 是加权模板范数，不能直接当作搜索输出的信噪比或物理流量。

输出文件的 `background` 和 `injected` 都按 **时间 × 频率** 排列，两者相减可得到实际注入量。对应坐标是 `time_ms` 和 `frequency_mhz`。物理参数在 `config_json`，注入记录在 `report_json`。查看数组时用 `np.load(..., allow_pickle=False)`。

## 3. 复核论文使用的模板

```bash
python examples/check_templates.py --family P01
python examples/check_templates.py --convergence --plot outputs/templates.png
python web/build.py
python -m pytest -q
```

第一条只算 P01。第二条对八类模板的全部 4096 个频道做 8 节点和 16 节点积分，并另存一张动态谱。第三条运行单元测试。全量验证中最占内存的是 P06，建议预留约 1 GiB 可用内存。

用[全精度基准表](docs/reference_templates.csv)核对每个频道保留的时间格数、最早和最晚的采样编号、峰值、积分和未加权范数。P01 应有 322 个时间格，峰值约 0.995971，积分约 113.30900 ms MHz，范数约 96.97675。不同平台最后几位浮点舍入可能不同。

## 4. 按用途检查代码

| 要检查的内容 | 从这里开始 |
| --- | --- |
| 高斯时间轮廓、频谱、色散、漂移、散射与多分量 | [frb_simulator.py](src/frb_simulator.py)、[profiles.py](src/profiles.py)、[spectral.py](src/spectral.py)、[propagation.py](src/propagation.py) |
| 有限时间和频道宽度的平均、噪声和量化 | [instrument.py](src/instrument.py) 的 `sample_signal` 和 `observe` |
| 论文八类信号、稀疏积分和浮点注入 | [injection.py](src/injection.py) 的 `family_signal`、`sparse_template` 和 `inject_float32` |
| 演示、独立数值复核 | [注入示例](examples/inject_demo.py)、[全频道核验](examples/check_templates.py)、[测试目录](tests) |
| 可选的 8 位 PSRFITS 写入 | [独立示例](examples/psrfits_demo.py)、[读取器](src/psrfits.py)、[写入器](src/psrfits_injection.py) |

[configs](configs) 里的十个 YAML 演示可调物理模型，命令行会在采样格中心求值。论文注入使用同一个物理模型对时间和频道积分。请用 `family_signal` 复现实验参数，用实际观测网格计算模板。比如 `drift.yaml` 是三分量演示，论文 P07 是单分量。

若要改参数或接入自己的背景，请看[英文 API 示例](README.md)。使用真实 PSRFITS 前请核对闰秒表、时间基准、极化和量化约定。

## 署名与许可

本项目公开提供原创代码、文档和参考结果供查阅，暂未授予开源许可。第三方资料保留各自的许可和署名要求，详见[第三方声明](NOTICE.md)和[数值验证](docs/validation.md)。
