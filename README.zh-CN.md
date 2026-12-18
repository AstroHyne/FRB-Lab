# FRB Lab

[English](README.md) · [原理与参数](原理与参数.md) · [在线演示](https://thinking-park.pages.dev/static/frb-lab/)

FRB Lab 是一个用 Python 生成快速射电暴（FRB）动态谱的模拟器。它从一个或多个子脉冲出发，计算信号在传播和接收过程中如何改变。你可以保存各分量的动态谱，也可以将合成信号注入 Stokes I 数据，研究搜索算法对不同形态的响应。

## 模型

### 1. 本征辐射

**时间轮廓与漂移。** 在每个频率上，第 $`i`$ 个子脉冲都有一个高斯时间轮廓。设 $`u`$ 为相对脉冲中心的时间，$`W_i`$ 为时间半高全宽，$`b_i`$ 为参考频率 $`\nu_r`$ 处的峰值时刻。

```math
G_i(u)=\exp\left[-4\ln 2\left(\frac{u}{W_i}\right)^2\right],
\qquad T_i(\nu)=b_i+s_i(\nu-\nu_r).
```

启用漂移时，斜率 $`s_i`$ 是漂移率 $`r_i=d\nu/dt`$ 的倒数。设置 `drift_rate=0` 时，程序直接取 $`s_i=0`$。例如，漂移率为 −20 MHz/ms 时，频率每降低 20 MHz，峰值就晚到 1 ms。

**频谱包络。** 高斯谱 $`Q_i`$ 决定辐射集中在哪个频段，幂律谱 $`P_i`$ 描述强度随频率的变化趋势。

```math
Q_i(\nu)=\exp\left[-4\ln 2\left(\frac{\nu-\nu_i}{B_i}\right)^2\right],
\qquad P_i(\nu)=\left(\frac{\nu}{\nu_{s,i}}\right)^{\alpha_i}.
```

$`\nu_i`$ 和 $`B_i`$ 是高斯谱的中心频率和半高全宽，$`\alpha_i`$ 是谱指数，$`\nu_{s,i}`$ 是幂律的参考频率。每个分量的频谱 $`S_i`$ 可取高斯谱、幂律谱或两者的乘积。

**分量叠加。** 用 $`A`$ 控制整体振幅，用 $`a_i`$ 设置各分量的相对权重。将各分量在同一时频位置的强度相加，得到本征动态谱。

```math
I_0(t,\nu)=A\sum_{i=1}^{N} a_i S_i(\nu)\,G_i\bigl(t-T_i(\nu)\bigr).
```

### 2. 传播效应

**色散。** 所有分量共享同一个色散量 DM。冷等离子体使低频信号更晚到达，各频率相对 $`\nu_r`$ 的时延和色散后的动态谱为

```math
\begin{aligned}
L_D(\nu)&=K\,\mathrm{DM}\left(\nu^{-2}-\nu_r^{-2}\right),\\
I_D(t,\nu)&=I_0\bigl(t-L_D(\nu),\nu\bigr).
\end{aligned}
```

频率用 MHz、DM 用 pc cm⁻³、时间用 ms 时，$`K=4.148808\times10^6`$。按正确的 DM 消色散会去掉这项共同延迟，分量自身的漂移仍然保留。

**散射。** 多径传播让部分信号延迟到达，在脉冲后沿形成拖尾。模拟器将每个频道的轮廓与单位面积的单边指数核卷积。设 $`\tau_s`$ 为频率 $`\nu_s`$ 处的散射时标，$`\beta`$ 控制其频率依赖。

```math
\begin{aligned}
\tau_\nu&=\tau_s\left(\frac{\nu}{\nu_s}\right)^{-\beta},\\
I_{\mathrm{sc}}(t,\nu)&=\int_0^\infty I_D(t-v,\nu)\,\frac{e^{-v/\tau_\nu}}{\tau_\nu}\,dv.
\end{aligned}
```

散射保留完整时间轴上的脉冲面积。散射时标设为零时跳过卷积。

**闪烁。** 同一次爆发的各分量共享一组随频率起伏的增益。频道 $`j`$ 的复高斯场 $`E_j`$ 的实部和虚部相互独立，均值为零、方差均为 1/2。[闪烁模块](src/modulation.py)让相邻频道的场相关，从而产生均值为 1 的增益。

```math
\begin{aligned}
m_j&=1+d\left(|E_j|^2-1\right),\\
\operatorname{Cov}(m_j,m_k)&=d^2\exp\left(-\frac{|\nu_j-\nu_k|}{B_{\mathrm{sc}}}\right).
\end{aligned}
```

$`d`$ 是闪烁深度，取值从 0 到 1。频道间隔达到闪烁带宽 $`B_{\mathrm{sc}}`$ 时，增益协方差降至零间隔值的 1/e。闪烁带宽与散射时标可独立设置。

### 3. 仪器响应

**采样。** `simulate` 在每个时频格的中心取值。[仪器模型](src/instrument.py)则在第 $`j`$ 个频道和第 $`n`$ 个时间格内做平均，计入有限频道宽度 $`\Delta\nu`$ 和积分时间 $`\Delta t`$ 对窄脉冲的影响。

```math
R_{jn}=\frac{1}{\Delta\nu\,\Delta t}
\int_{\nu_j-\Delta\nu/2}^{\nu_j+\Delta\nu/2}
\int_{t_n-\Delta t/2}^{t_n+\Delta t/2} I_{\mathrm{sc}}(t,\nu)\,dt\,d\nu.
```

**基线与噪声。** 设 $`R_{jn}`$ 为无噪声的采样信号，$`B`$ 为基线。可选的闪烁增益只作用于信号，随后每个时频格独立加入标准差为 $`\sigma_{\mathrm N}`$ 的高斯噪声。

```math
X_{jn}=B+m_j R_{jn}+\epsilon_{jn},
\qquad \epsilon_{jn}\sim\mathcal{N}(0,\sigma_{\mathrm N}^2).
```

`observe` 默认不施加闪烁，即 $`m_j=1`$。[场景回放](examples/render_scene.py)在中心采样后、加入噪声前施加闪烁增益。

**量化。** 默认保留浮点数。选择 $`b`$ 位整数量化时，将输入范围 $`[L,U]`$ 线性映射到整数码，四舍五入后将越界值限制在两端。

```math
C_{jn}=\operatorname{clip}\left(
\left\lfloor\frac{X_{jn}-L}{U-L}(2^b-1)+\frac12\right\rfloor,
0,2^b-1\right).
```

### 八种模拟形态

下图共用同一色标。所有模板的 DM 均为 500 pc cm⁻³，各分量的本征时间半高全宽均为 2 ms。图中仅扣除了色散时延，未加入闪烁或接收机噪声。

![八类模拟动态谱。横轴为相对时间，纵轴为频率，颜色表示强度。](docs/templates.png)

| 模板 | 相对基准模型改变了什么 | 动态谱中的表现 |
| --- | --- | --- |
| P01 | 单个高斯分量，中心频率 1250 MHz，谱宽 50 MHz | 窄带单脉冲，作为基准 |
| P02、P03 | 中心频率分别改为 1125、1375 MHz | 亮斑沿频率轴下移或上移 |
| P04、P05 | 谱宽增至 150 MHz，或改用谱指数为 0 的幂律谱 | 亮斑变宽，或覆盖整个观测频带 |
| P06 | 1250 MHz 处的散射时标设为 3 ms | 脉冲向晚到一侧拖尾，峰值降低 |
| P07 | 本征漂移率设为 −20 MHz/ms | 低频更晚到达，消色散后仍有斜率 |
| P08 | 增加一个延迟 4 ms、相对振幅为 0.7 的分量 | 同一频带出现两个脉冲 |

## 使用方法

### 用 Python 生成动态谱

在仓库根目录运行以下命令（已用 Python 3.12 验证）。

```bash
python -m pip install -r requirements.txt
python src/frb_simulator.py --config configs/drift.yaml --output outputs/drift.npz
```

[drift.yaml](configs/drift.yaml) 中的三个子脉冲分别以 1400、1250、1100 MHz 为中心。修改 `components` 中的脉宽、谱宽、时刻和漂移率即可构造新形态。这条命令生成无噪声的中心采样结果，强度使用任意线性单位，未经绝对流量定标。

用 NumPy 读取总动态谱和单个分量。

```python
import numpy as np

with np.load("outputs/drift.npz", allow_pickle=False) as burst:
    time_ms = burst["time_ms"]
    frequency_mhz = burst["frequency_mhz"]
    intensity = burst["intensity"]              # (128, 3400)
    components = burst["component_intensity"]   # (3, 128, 3400)
```

`intensity` 按 **频率 × 时间** 排列。`components` 的第一维是分量编号，沿该维求和得到总动态谱。[信号注入示例](examples/inject_demo.py)使用的 Stokes I 背景则按 **时间 × 频率** 排列。

### 可视化演示

[在 Thinking Park 在线体验](https://thinking-park.pages.dev/static/frb-lab/)或[下载离线网页](https://github.com/AstroHyne/FRB-Lab/blob/site/FRB-Lab.html)，可以对照消色散前后的动态谱，观察模型参数如何改变脉冲形态，并与[实测爆发](docs/observations.md)比较。

[16 个形态预设](src/morphologies.py) · [数值验证](docs/validation.md) · [第三方声明](NOTICE.md)

项目原创代码、文档和参考结果公开供查阅，暂未授予开源许可。
