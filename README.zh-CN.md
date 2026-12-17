# FRB Lab

[English](README.md) · [模型与参数详解](原理与参数.md) · [在线演示](https://thinking-park.pages.dev/static/frb-lab/)

FRB Lab 是一个用 Python 生成快速射电暴（FRB）动态谱的模拟器。它将一次爆发表示为一个或多个子脉冲的叠加，分别描述本征辐射、传播效应和仪器采样。可以单独保存各分量的动态谱，也可以把合成信号注入已有的 Stokes I 数据，研究搜索算法对不同形态的响应。

## 不同形态是怎样产生的？

下图中的八类模板具有相同的色散量（DM = 500 pc cm⁻³），每个分量的本征时间半高全宽均为 2 ms。图中已扣除冷等离子体色散时延，保留了本征漂移和散射，八幅图共用同一色标。

![八类模拟动态谱。横轴为相对时间，纵轴为频率，颜色表示强度。](docs/templates.png)

| 模板 | 相对基准模型改变了什么 | 动态谱中的表现 |
| --- | --- | --- |
| P01 | 单个高斯分量，中心频率 1250 MHz，谱宽 50 MHz | 窄带单脉冲，作为基准 |
| P02、P03 | 中心频率分别改为 1125、1375 MHz | 亮斑沿频率轴下移或上移 |
| P04、P05 | 谱宽增至 150 MHz，或改用谱指数为 0 的幂律谱 | 亮斑变宽，或覆盖整个观测频带 |
| P06 | 1250 MHz 处的散射时标设为 3 ms | 脉冲向晚到一侧拖尾，峰值降低 |
| P07 | 本征漂移率设为 −20 MHz/ms | 低频更晚到达，消色散后仍有斜率 |
| P08 | 增加一个延迟 4 ms、相对振幅为 0.7 的分量 | 同一频带出现两个脉冲 |

### 1. 构造本征动态谱

在给定频率 $\nu$ 上，每个子脉冲的时间轮廓都是高斯函数。把各分量的强度相加，得到本征动态谱

$$
I_0(t,\nu)=A\sum_{i=1}^{N} a_i S_i(\nu)
\exp\!\left[-4\ln 2\left(\frac{t-t_i(\nu)}{W_i}\right)^2\right].
$$

$A$ 控制整次爆发的振幅。第 $i$ 个分量的相对振幅为 $a_i$，时间半高全宽为 $W_i$，脉冲中心为 $t_i(\nu)$。频谱包络 $S_i(\nu)$ 决定各频率上的相对强度，可选高斯谱、幂律谱或两者的乘积。高斯谱的中心频率和半高全宽分别决定亮斑在频率轴上的位置和宽度。

设 $t_0$ 是参考时刻，$\delta t_i$ 是该分量在参考频率 $\nu_{\mathrm{ref}}$ 处的时间偏移。当本征漂移率 $r_i=d\nu/dt$ 非零时，

$$
t_i(\nu)=t_0+\delta t_i+\frac{\nu-\nu_{\mathrm{ref}}}{r_i}.
$$

代码约定 `drift_rate=0` 时省略最后一项。以 P07 为例，从 1275 MHz 到 1225 MHz，脉冲中心推迟了 $(1225-1275)/(-20)=2.5$ ms。多个分量即使各自都没有漂移，只要较晚的分量中心频率更低，也能形成整体向下排列的亮斑。

### 2. 加入传播效应与仪器响应

所有分量共享同一个 DM。色散将每个分量的中心平移 $\Delta t_{\mathrm{DM}}=K\,\mathrm{DM}\,(\nu^{-2}-\nu_{\mathrm{ref}}^{-2})$。频率以 MHz、DM 以 pc cm⁻³、时延以 ms 表示时，$K=4.148808\times10^6$。按正确的 DM 消色散只能扣除这项共同延迟，因此 P07 仍保留本征漂移。

散射通过单位面积的单边指数核与脉冲轮廓卷积实现，时标随频率变化，$\tau(\nu)=\tau_s(\nu/\nu_s)^{-\beta}$。在完整时间轴上，卷积保持各频道的时间积分。有限观测窗口可能截断拖尾。

[模拟器](src/frb_simulator.py)的 `simulate` 在时频格中心求值，输出按 **频率 × 时间** 排列，强度采用任意线性单位，未经绝对流量定标。[仪器模型](src/instrument.py)可对每个频道和采样时段做积分平均，再加入噪声并量化。[注入模块](src/injection.py)可把信号叠加到按 **时间 × 频率** 排列的 Stokes I 背景副本上。

## 用 Python 生成一次爆发

在仓库根目录运行以下命令（已用 Python 3.12 验证）。

```bash
python -m pip install -r requirements.txt
python src/frb_simulator.py --config configs/drift.yaml --output outputs/drift.npz
```

[drift.yaml](configs/drift.yaml) 定义了三个子脉冲。它们的中心频率依次为 1400、1250、1100 MHz，漂移率分别为 −20、−16、−12 MHz/ms。输出文件中的 `time_ms` 和 `frequency_mhz` 是采样坐标，`intensity` 是总动态谱，`component_intensity` 单独保存每个分量的传播后动态谱。修改配置中的 `components` 即可构造新的形态。

[16 个形态预设](src/morphologies.py) · [信号注入示例](examples/inject_demo.py) · [数值验证](docs/validation.md) · [第三方声明](NOTICE.md)

## 可视化演示

[Thinking Park 上的 FRB Lab](https://thinking-park.pages.dev/static/frb-lab/) 以交互方式展示模型。可以对照消色散前后的动态谱，观察脉宽、频谱、漂移和散射对爆发形态的影响，并将模拟形态与[实测爆发](docs/observations.md)比较。也可[下载离线网页](https://github.com/AstroHyne/FRB-Lab/blob/site/FRB-Lab.html)。

项目原创代码、文档和参考结果公开供查阅，暂未授予开源许可。
