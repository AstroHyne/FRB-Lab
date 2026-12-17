// Static labels and shared scientific terminology. Only the original text
// nodes are bound, so changing language never replaces live form controls.
(() => {
'use strict';
const catalog={
  'FRB Lab · 快速射电暴模拟器 · Thinking Park':'FRB Lab · Fast Radio Burst Simulator · Thinking Park',
  '实验室视图':'Lab views','界面语言':'Language','模拟器':'Simulator',
  '形态图鉴':'Morphology Gallery','观测对照':'Observations','原理与参数':'Theory and Parameters',
  '快速射电暴模拟器':'Fast Radio Burst Simulator',
  '信号设置':'Signal','本征形态':'Intrinsic emission','脉冲形态模板':'Pulse template',
  '频谱形态':'Spectrum','高斯谱':'Gaussian','幂律谱':'Power law','高斯 × 幂律':'Gaussian × power law',
  '随机生成':'Randomize','随机生成一个模板':'Generate a random pulse template',
  '重置参数':'Reset','恢复当前模板和初始观测参数':'Restore this template and its initial observing settings',
  '传播效应':'Propagation','DM 联动':'DM linked','DM 独立':'DM unlinked',
  '动态谱对照':'Dynamic spectra','量化位深':'Bit depth','整数计数':'Integer counts',
  '无符号整数演示':'Unsigned integer demo','导出':'Export','原始计数':'Raw counts',
  '动态谱对比图':'Dynamic spectra','完整场景':'Full scene','Python 生成器配置':'Python configuration',
  '消色散前':'Before dedispersion','消色散后':'After dedispersion',
  '放大消色散前的动态谱':'Enlarge the raw dynamic spectrum','放大消色散后的动态谱':'Enlarge the dedispersed dynamic spectrum',
  '消色散前的频率平均轮廓与动态谱':'Band-averaged profile and dynamic spectrum before dedispersion',
  '消色散后的频率平均轮廓与动态谱':'Band-averaged profile and dynamic spectrum after dedispersion',
  '计数 (counts)':'Counts','统一时间轴':'Match time axes','到达轨迹':'Arrival tracks','背景噪声':'Noise',
  '半高点间色散时延':'Delay across FWHM','拟合谱宽 FWHM':'Fitted bandwidth (FWHM)',
  '残余 DM':'Residual DM','时间采样间隔':'Time sample interval',
  '消色散时间轮廓':'Dedispersed profile','脉冲窗内频谱':'On-pulse spectrum',
  '消色散后全频带平均计数减去背景基线，单位为 counts':'Baseline-subtracted mean counts across the full band after dedispersion',
  '各频道窗内平均计数减去背景基线，单位为 counts':'Baseline-subtracted mean counts per channel in the on-pulse window',
  '接收机与采样':'Receiver and sampling','接收机噪声':'Receiver noise','随机种子':'Random seed',
  '更换随机种子':'Choose a new random seed','基线与量化':'Baseline and quantization',
  '原始计数范围':'Raw count range','超量程样本 / 全部样本':'Clipped / total samples',
  '观测网格':'Sampling grid','FAST 观测配置':'FAST observing setup','FAST 终端配置':'FAST backend setup',
  '演示':'Demo','频道数':'Channels','FAST 脉冲星终端':'FAST pulsar backend','采样间隔':'Sample interval',
  '自动（随脉宽）':'Auto by width','频率 × 时间':'Channels × time bins','频道宽度':'Channel width',
  '频谱采样率':'Spectrum sampling rate','时间跨度':'Record duration',
  '横轴向右为时间增加，纵轴向上为频率升高。各图已消色散并关闭噪声，时间范围各自调整。颜色共用 8 位量程（0–255 counts）。点击可载入模板。':
    'Time increases to the right and frequency increases upward. Each dedispersed, noise-free example has its own time axis. All share an 8-bit scale (0–255 counts). Select a template to load it in the simulator.',
  '单分量':'Single component','多分量':'Multiple components',
  '卡片总览':'Browse all','上一次爆发':'Previous burst','下一次爆发':'Next burst',
  '观测样本':'Bursts','清除筛选':'Clear filters','搜索源名、编号或形态':'Source, ID or morphology',
  '筛选望远镜':'Filter by telescope','全部望远镜':'All telescopes','实测动态谱缩略图':'Observed dynamic spectra',
  '没有匹配的爆发':'No matching bursts','显示全部样本':'Show all bursts',
  '单分量拟合':'Single-component fit','查看残差':'Show residuals',
  '实测值':'Observed','拟合值':'Model fit','实测轮廓与动态谱':'Observed profile and dynamic spectrum',
  '模拟或残差轮廓与动态谱':'Model or residual profile and dynamic spectrum',
  '归一化读数（无量纲）':'Normalized intensity','残差（无量纲）':'Residuals',
  '分量数':'Components','有效像素数':'Valid pixels','像素相关系数 r':'Pixel correlation r',
  '残差均方根 / 实测峰值':'Residual RMS / observed peak',
  '观测数据':'Data source','拟合分量':'Fitted components','中心时刻':'Time','频率':'Frequency',
  '时宽':'Width','带宽':'Bandwidth','拟合振幅':'Amplitude','无量纲':'unitless',
  '时宽和带宽均为半高全宽。':'Both temporal and spectral widths are full widths at half maximum (FWHM).',
  '拟合方法与读数约定':'Fitting method and plot conventions',
  '对已消色散的动态谱逐频道扣除基线，再将每个观测窗口内的有效像素值除以该窗口的实测峰值。两图共用时频网格和有效像素。顶部曲线逐时刻对有效频道取平均，以实测曲线的峰值时刻为时间零点。':
    'We subtract the baseline in each channel of the dedispersed dynamic spectrum and divide all valid pixels in each window by its observed peak. Both panels use the same time and frequency bins and the same valid pixels. The upper curves show the mean over valid channels at each time. The peak of the observed profile defines time zero.',
  '根据实测动态谱目测确定分量数和初始位置。每个分量由振幅、时间高斯函数和频率高斯函数相乘得到。对所有有效像素赋予相同权重，分别用最小二乘法拟合单分量和多分量模型。':
    'We choose the number of components and their initial positions by inspecting the observed dynamic spectrum. Each component is the product of an amplitude, a Gaussian in time and a Gaussian in frequency. We fit the single-component and multicomponent models separately by least squares, giving every valid pixel equal weight.',
  '逐像素用实测值减去拟合值得到残差，暖色表示正值，冷色表示负值。用所有有效像素计算实测值与拟合值的皮尔逊相关系数，以及残差的均方根。':
    'We subtract the fitted value from the observed value in each pixel. Warm colors mark positive residuals and cool colors mark negative residuals. We use all valid pixels to compute the Pearson correlation between the data and the model and the root mean square of the residuals.',
  '关闭':'Close',
  // Presets
  '窄带单脉冲':'Narrowband pulse','高斯谱宽 50 MHz':'50 MHz Gaussian spectrum',
  '高斯谱宽 150 MHz':'150 MHz Gaussian spectrum','低频窄带':'Low-frequency narrowband pulse',
  '高频窄带':'High-frequency narrowband pulse','平坦频谱':'Flat spectrum',
  '窄带散射':'Scattered narrowband pulse','向下漂移':'Downward drift','双脉冲':'Double pulse',
  '三级下漂':'Three drifting sub-bursts','向上漂移':'Upward drift','等间隔脉冲':'Equally spaced pulses',
  '微秒子脉冲':'Microsecond sub-bursts','斑块频谱':'Patchy spectrum',
  '低频更亮的幂律谱':'Power law brighter at low frequencies','宽带散射':'Scattered broadband pulse','随机模板':'Random template',
  // Scalar inputs
  '输入 DM':'Input DM','消色散 DM':'Trial DM','散射时标 τ':'Scattering time τ','散射指数 β':'Scattering index β',
  '本征脉宽 FWHM':'Intrinsic pulse FWHM','首分量脉宽 FWHM':'First pulse FWHM','本征漂移率':'Intrinsic drift rate',
  '高斯中心频率':'Gaussian center','谱中心整体平移':'Frequency shift','高斯谱宽 FWHM':'Gaussian FWHM',
  '首分量谱宽 FWHM':'First spectral FWHM','谱指数 α':'Spectral index α','谱参考频率':'Spectral reference',
  '频带下限':'Lower band edge','频带上限':'Upper band edge','模板振幅 A':'Amplitude A',
  '背景基线 B':'Baseline B','噪声标准差 σ':'Noise RMS σ','闪烁调制深度':'Modulation index',
  '闪烁带宽':'Scintillation bandwidth'
};
let english=true;
const t=(zh,en=catalog[zh])=>english?en:zh;
const bindings=[];
function bind(value,assign){
  const original=value.trim();
  if(!/[\u3400-\u9fff]/.test(original))return;
  if(!Object.hasOwn(catalog,original))throw new Error('Missing English label: '+original);
  bindings.push(()=>assign(value.replace(original,t(original))));
}
// Capture the static HTML before the guide, gallery or data controls are mounted.
const walker=document.createTreeWalker(document.documentElement,NodeFilter.SHOW_TEXT);
while(walker.nextNode()){
  const node=walker.currentNode;
  if(!node.parentElement.closest('script,style,[data-lang]'))bind(node.data,value=>node.data=value);
}
for(const attr of ['aria-label','title','label','placeholder']){
  for(const el of document.querySelectorAll('['+attr+']'))bind(el.getAttribute(attr),v=>el.setAttribute(attr,v));
}
function set(lang){
  english=lang==='en';
  document.documentElement.lang=lang;
  for(const el of document.querySelectorAll('[data-lang]'))el.setAttribute('aria-pressed',String(el.dataset.lang===lang));
  for(const render of bindings)render();
}
globalThis.FRBLocale={get en(){return english;},t,set,
  components:n=>n+t(' 个分量',n===1?' component':' components')};
set('en');
})();
