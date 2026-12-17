// Observation credits and descriptive labels. Keys also identify the fitted arrays.
(() => {
"use strict";
const chime={
  telescope:'CHIME',paper:'https://doi.org/10.3847/1538-4365/ac33ab',credit:'CHIME/FRB Collaboration (2021)',link:'https://doi.org/10.11570/21.0007',
  note:'剔除异常频道，扣除基线，每 256 个频道合并为一个 6.25 MHz 频组。',
  noteEn:'We masked anomalous channels, subtracted the baseline and averaged the valid channels in groups of 256 to form 6.25 MHz bins.'
};
const eff={
  telescope:'Effelsberg',credit:'A. B. Pearlman 等 (2024)',link:'https://doi.org/10.5281/zenodo.13359005',cc:true,
  creditEn:'A. B. Pearlman et al. (2024)',
  note:'按公开掩膜剔除无效样本，扣除基线，合并相邻频道并截取峰值附近的时段。',
  noteEn:'We used the published mask to exclude invalid samples, subtracted the baseline, averaged adjacent channels and selected a time window around the peak.'
};
const ata={
  telescope:'ATA',credit:'Param Joshi (2026)',link:'https://doi.org/10.5281/zenodo.24268814',cc:true,
  note:'艾伦望远镜阵列。屏蔽空频道并逐道扣除中位数，每 48 道合并为一个 24 MHz 频组，按平均轮廓峰值取窗。',
  noteEn:'Allen Telescope Array. We masked empty channels, subtracted the median in each channel and averaged groups of 48 channels into 24 MHz bins. We centered the window on the peak of the frequency-averaged profile.'
};
const gbt={
  telescope:'Green Bank',credit:'M. P. Snelders 等 (2023)',link:'https://doi.org/10.5281/zenodo.8112803',cc:true,
  creditEn:'M. P. Snelders et al. (2023)',
  note:'只截取 15 个频道，覆盖约 43.95 MHz。校正频道间时延，按各自背景标准化两路自相关功率后求和。局部窗口不能确定完整发射带宽。',
  noteEn:'We selected 15 channels spanning about 43.95 MHz and corrected the delays between channels. We standardized the two autocorrelation power series using their respective backgrounds, then added them. The narrow subband limits what we can infer about the total emission bandwidth.'
};
const samples={};
function add(id,origin,name,tag,type,hint,typeEn,hintEn){
  samples[id]={...origin,name,tag,type,hint,typeEn,hintEn};
}
function catalog(tag,...description){
  add(tag==='20181222A'?'CH':'FRB'+tag,chime,'FRB '+tag,tag,...description);
}
function burst(id,origin,source,tag,...description){
  add(id,origin,'FRB '+source+' · '+tag,tag,...description);
}
catalog('20181222A','多峰下漂','重复源 FRB 20180916B 的一次爆发。亮斑从约 720 MHz 逐渐移到 650 MHz，最亮的两个峰只相隔约 2 ms。',
  'Downward drift across peaks','This burst comes from the repeating source FRB 20180916B. Bright patches drift from about 720 to 650 MHz. The two strongest peaks in the frequency-averaged profile are about 2 ms apart.');
catalog('20190124C','分离双峰','频率平均轮廓的两个主峰相隔约 9.83 ms，后一个峰更集中在低频段。',
  'Separated double peak','The two main peaks in the frequency-averaged profile are about 9.83 ms apart. The later peak is concentrated at lower frequencies.');
catalog('20181119B','宽带长尾','读数在峰前迅速上升，峰后持续数十毫秒。多个对称高斯分量可以近似这种不对称轮廓，不能单凭拟合认定拖尾的成因。',
  'Broadband burst with a long tail','The signal rises sharply and persists for tens of milliseconds after the peak. A sum of symmetric Gaussians approximates this asymmetric profile without identifying the physical origin of the tail.');
burst('obs7',ata,'20240114A','07','多簇下漂','早期亮斑集中在 2 GHz 附近，随后较亮的脉冲分布到 1.8 GHz 附近，频率与到达时间同时变化。',
  'Downward drift across clusters','The earliest bright patches cluster near 2 GHz. Later, brighter pulses extend down to about 1.8 GHz.');
burst('B3',eff,'20200120E','B3','微秒结构','约 1330 MHz 的窄带主峰与较高频的弱信号几乎同时出现。最窄的拟合分量接近时间采样间隔。',
  'Microsecond structure','A narrowband peak near 1330 MHz coincides closely with weaker emission at higher frequencies. The narrowest fitted component is about one time sample wide.');
catalog('20190111A','阶梯式下漂','三组亮斑先后出现在不同频段。前两个主峰相隔约 2.95 ms，第三组较弱，出现在约 8 ms 处。',
  'Stepwise downward drift','Three successive clusters occupy progressively lower frequency bands. The first two main peaks are about 2.95 ms apart. The weaker third cluster appears near 8 ms.');
catalog('20190116C','高频侧单峰','信号集中在频带上半部，约 685 MHz 处最亮。频率平均轮廓只有一个显著的窄峰。',
  'Single peak at high frequencies','The signal lies mainly in the upper half of the band and peaks near 685 MHz. The frequency-averaged profile shows one prominent narrow peak.');
catalog('20190117A','低频窄带','主峰集中在约 510 MHz，主峰之前可见较弱的信号。绝大部分高频频道只有背景起伏。',
  'Low-frequency narrowband burst','Weak emission precedes the main peak near 510 MHz. Most high-frequency channels show only background fluctuations.');
catalog('20181028A','低频多簇','约 480 MHz 附近有多组相隔十几毫秒的亮斑。缺测频道穿过信号带，局部空白不能用来推断发射中断。',
  'Low-frequency clusters','Several clusters near 480 MHz are roughly 10–20 ms apart. Blank strips across the signal mark missing channels.');
catalog('20190122C','重叠多峰','主峰之后约 5 ms 和 8 ms 处仍有局部峰值，低频一侧延续更久。',
  'Overlapping peaks','Local maxima occur about 5 ms and 8 ms after the main peak. The signal lasts longer at lower frequencies.');
catalog('20190202A','低频亮峰','窄脉冲在频带下半部最亮。主峰附近有多条缺测频带，频谱形状仅由保留的频道约束。',
  'Bright low-frequency peak','This narrow pulse peaks in the lower half of the band. Several frequency ranges near the peak are missing, so only the remaining channels constrain the spectrum.');
catalog('20190228A','高频侧长尾','信号集中在约 700 MHz，主峰消退后还留有较长的弱尾。',
  'High-frequency tail','The signal is concentrated near 700 MHz. A long, faint tail follows the main peak.');
catalog('20190303B','低频展宽','高频端的亮峰较窄。向低频移动时，峰值出现得更晚，峰后的亮带也持续更久。',
  'Broadening at low frequencies','The bright peak is narrow at the high-frequency end of the band. At lower frequencies, the peak arrives later and the emission persists longer after the peak.');
catalog('20190423A','近邻双峰','两个局部峰值相隔约 3.93 ms。较晚的峰主要出现在频带下沿，谱宽可能受频带截断影响。',
  'Close double peak','Two local maxima are about 3.93 ms apart. The later peak lies near the lower band edge, which may truncate its measured bandwidth.');
catalog('20190425A','宽带窄脉冲','大部分信号集中在一两个时间格内，亮带沿频率方向延伸。峰宽受约 0.98 ms 的采样间隔限制。',
  'Short broadband pulse','Most of the signal spans a broad range of frequencies within one or two time bins. The sampling interval of about 0.98 ms limits the precision of the width measurement.');
burst('obs64',ata,'20240114A','64','强峰与弱峰','约 3 GHz 的窄亮峰之后还有较弱的脉冲。不同峰的振幅相差明显。',
  'Strong and weak peaks','Weaker pulses follow a bright, narrow peak near 3 GHz. The peak amplitudes differ markedly.');
burst('obs84',ata,'20240114A','84','三簇结构','接近 3 GHz 的三组信号时间间隔不等。最早的一组较弱，中间一组最亮。',
  'Three clusters','Three clusters near 3 GHz have unequal time separations. The first is faint and the middle one is brightest.');
burst('obs94',ata,'20240114A','94','高频双峰','约 3.9 GHz 的两个亮斑相隔约 0.9 ms，覆盖的频带相近，振幅不同。',
  'High-frequency double peak','Two bright patches near 3.9 GHz are about 0.9 ms apart. They cover similar frequency ranges and differ in amplitude.');
burst('B2',eff,'20200120E','B2','窄带斑块','在约 1310 MHz 和 1360 MHz 处同时存在明亮而分离的窄频斑块。',
  'Narrowband patches','Two distinct, bright narrowband patches appear at the same time near 1310 and 1360 MHz.');
burst('B4',eff,'20200120E','B4','微秒多峰','约 1396 MHz 的亮带内可见多个峰，频率平均轮廓的两个局部峰相隔约 56 μs。',
  'Multiple microsecond peaks','Several peaks lie within a bright band near 1396 MHz. Two local maxima of the frequency-averaged profile are about 56 μs apart.');
burst('B9',{...eff,note:'扣除各频道基线，每 8 道合并，时间步长保持 64 μs。',
  noteEn:'We subtracted each channel’s baseline, averaged groups of 8 channels and retained the 64 μs sampling interval.'},
  '20200120E','B9','未分辨窄峰','信号主要集中在一个 64 μs 时间格，约 1300 MHz 一带最亮。该采样不足以给出精确的本征脉宽。',
  'Unresolved narrow peak','Most of the signal falls in one 64 μs time bin and peaks near 1300 MHz. The intrinsic pulse width remains unresolved at this sampling interval.');
burst('S30',gbt,'20121102A','B30','微秒短脉冲','这里仅展示约 6.2 GHz 的局部频带。峰附近可见相隔数微秒的亮点，个别频道的起伏很强。',
  'Microsecond pulse','This window covers a subband near 6.2 GHz. Bright spots a few microseconds apart appear near the peak, with strong fluctuations in some channels.');
burst('S43',gbt,'20121102A','B43','微秒频谱斑块','局部子带内，4977 MHz 和 4991 MHz 附近的增强出现在相近时刻。两组亮斑的时间宽度不同。',
  'Microsecond spectral patches','Patches near 4977 and 4991 MHz brighten at nearly the same time within this subband. They have different durations.');
globalThis.FRBRecords=samples;
})();
