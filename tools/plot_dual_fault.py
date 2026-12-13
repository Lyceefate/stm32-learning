"""Run with Python 3.10+, NumPy and Matplotlib in the LED_Blink project."""
from pathlib import Path
import csv, sys
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
import numpy as np

root=Path(__file__).resolve().parents[1]
src=Path(sys.argv[1]) if len(sys.argv)>1 else root/'evidence/csv'
out=root/'evidence/plots'
out.mkdir(exist_ok=True,parents=True)
font=next((f for f in ['Microsoft YaHei','Noto Sans CJK SC','Source Han Sans SC','SimHei'] if f in font_manager.get_font_names()),None)
if not font: raise RuntimeError('请安装微软雅黑或 Noto Sans CJK SC')
mpl.rcParams.update({'font.family':font,'axes.unicode_minus':False,'path.simplify':False,'font.size':12})
a,b,ink,gray,grid,red,green='#1160b6','#d45814','#122e43','#466073','#d8e3ea','#ae3359','#08766b'
cases=[
('normal','公共供电恢复与双轴软启动','双轴在第 3 个高电压采样点恢复输出，起始 PWM 均为 825。',[(5.8,'双轴恢复')]),
('A_inject','A 轴故障锁定与独立复位','A 轴锁定期间，B 轴从 65 RPM 升至 100 RPM。复位只清除 A 轴目标。',[(6.6,'A 锁定'),(29.95,'B 目标 100'),(58.2,'A 复位'),(61.85,'A 目标 65')]),
('B_inject','B 轴故障锁定与独立复位','B 轴锁定期间，A 轴从 65 RPM 升至 100 RPM。复位只清除 B 轴目标。',[(6.5,'B 锁定'),(19.6,'A 目标 100'),(35.75,'B 复位'),(43.35,'B 目标 65')]),
('A_cut_recover','A 轴锁定期间的公共断电与恢复','恢复供电后，只有 B 轴起转。A 轴继续锁定 14.35 s，直到手动复位。',[(8.7,'A 锁定'),(14.1,'确认断电'),(21.25,'B 恢复'),(35.6,'A 复位'),(40.4,'A 目标 65')]),
('AB_reset','双轴故障锁定与全局复位','双轴共同锁定 18.15 s，期间 PWM 与积分均为零。全局复位后，两轴分别重新启动。',[(6.65,'A 锁定'),(11.7,'B 锁定'),(29.85,'全局复位'),(34.2,'A 目标 65'),(40.6,'B 目标 65')])]
for i,(key,title,summary,events) in enumerate(cases,1):
    stem='2026-12-13_dual_fault_'+key
    with (src/(stem+'.csv')).open(encoding='utf-8-sig') as f:
        rows=list(csv.DictReader(f))
    d={k:np.array([float(r[k]) for r in rows]) for k in rows[0]}
    t=d['t_ms']/1000
    assert len(d)==13 and np.allclose(t,np.arange(len(t))*.05)
    edges=np.flatnonzero(np.logical_or.reduce([np.diff(d[k])!=0 for k in ('target','target_b','state','fault_a','fault_b')]))+1
    assert list(t[edges])==[x for x,_ in events], '仅适用于本次五组实验，请重新核对事件标注'
    with (src/(stem+'.log')).open(encoding='utf-8-sig') as f:
        log=list(csv.reader(f))[1:]
    assert len(log)==len(rows) and np.array_equal(np.array(log,float),np.array([list(r.values())[1:] for r in rows],float))
    fig=plt.figure(figsize=(16,10),facecolor='white')
    def txt(x,y,s,size=12,c=ink,w='normal',**kw):
        fig.text(x,y,s,fontsize=size,color=c,weight=w,va='center',**kw)
    txt(.04,.958,f'STM32F407    /    双电机控制实验     •     0{i}  /  05',12,green,'bold')
    txt(.955,.958,f'2026-12-13     /     {len(t):,} 帧     /     {t[-1]:.2f} s',12,gray,ha='right')
    txt(.04,.902,title,24,ink,'bold')
    txt(.04,.849,summary,14,gray)
    for n,(color,label,style) in enumerate([(a,'A 轴','-'),(b,'B 轴','-'),(gray,'目标转速','--')]):
        x=.694+n*.085
        fig.add_artist(Line2D([x,x+.025],[.902]*2,color=color,lw=2.5,ls=style))
        txt(x+.03,.902,label,12)
    left=.112; width=.843
    axes=[]
    for j,(base,h) in enumerate([(.565,.183),(.373,.154),(.207,.128),(.087,.087)]):
        ax=fig.add_axes([left,base,width,h]);axes.append(ax)
        ax.set_xlim(0,t[-1]);ax.set_xticks(np.arange(0,t[-1]+.001,5))
        ax.set_axisbelow(True);ax.grid(axis='x',color=grid,lw=.65)
        if j<3: ax.grid(axis='y',color=grid,lw=.7)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0,labelcolor=gray,labelsize=10.5,pad=6,labelbottom=j==3)
        for x,label in events:
            ax.axvline(x,color='#657e8d',lw=.95,ls=(0,(3,3)),zorder=1)
        if j==3:continue
        power=i in (1,4)
        name=['转速','PWM','电源采样' if power else '积分'][j]
        unit=['RPM','CCR','ADC' if power else '累计值'][j]
        txt(.019,base+h/2+.012,name,12,ink,'bold');txt(.019,base+h/2-.013,unit,10,gray)
        if j==2 and power:
            ax.set_ylim(-120,3020);ax.set_yticks([0,500,1500,2400,3000])
            ax.plot(t,d['raw12v'],color=green,lw=1.4)
            for v in [500,2400]:ax.axhline(v,color=red,lw=1,ls='--')
            continue
        top=[[80,120][i in (2,3)],2000 if i==4 else 1600,3000 if i in (2,3) else 2000][j]
        ax.set_ylim(-top*.055,top*1.02);ax.set_yticks(np.linspace(0,top,5 if top not in [3000,120] else 4))
        for suffix,c in [('',a),('_b',b)]:
            k=['actual','pwm','integral'][j]+suffix
            ax.plot(t,d[k],lw=1.4 if suffix else 1.85,color=c,alpha=.92,drawstyle='default' if j==0 else 'steps-post')
            if j==0:ax.step(t,d['target'+suffix],where='post',ls=(0,(5,4)),color=c,lw=1.1,alpha=.8)
    for n,(x,label) in enumerate(events):
        pos=left+width*x/t[-1]
        y=.776 if n%2==0 else .813
        txt(pos,y,f'{x:.2f} s  {label}',10.5,ink,'bold',ha='center',bbox=dict(facecolor='white',edgecolor='none',pad=1),zorder=8)
        fig.add_artist(Line2D([pos,pos],[.749,y-.013],color=gray,lw=.9))
    ax=axes[-1];ax.set_ylim(-.5,2.5);ax.set_yticks([2,1,0],['公共断电','A 轴锁定','B 轴锁定'])
    for y,k,c in [(2,'state',green),(1,'fault_a',a),(0,'fault_b',b)]:
        ax.axhspan(y-.32,y+.32,color='#edf2f5',zorder=0)
        ax.fill_between(t,y-.32,y+.32,where=d[k].astype(bool),step='post',color=c,lw=0)
        for z in np.where(np.diff(d[k])==-1)[0]:
            ax.fill_between(t[z:z+2],y-.32,y+.32,color=c,lw=0)
    txt(.04,.056,'时间 / s',10,gray)
    txt(.04,.023,'彩色条表示状态为 1    /    时间按每帧 50 ms 估算，事件取首个变化帧    /    '+('虚线阈值为 500 和 2400' if i==1 else '故障由软件注入，锁定时刻不等于注入时刻'),10,gray)
    txt(.958,.023,stem+'.csv',9,gray,ha='right')
    fig.savefig(out/(stem+'.png'),dpi=150)

    plt.close(fig)
    print(key,len(rows))

