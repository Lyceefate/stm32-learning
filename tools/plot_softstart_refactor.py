from pathlib import Path
import sys
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.lines import Line2D
font=next(f for f in ('Microsoft YaHei','Noto Sans CJK SC','SimHei','Source Han Sans SC') if f in fm.get_font_names())
mpl.rcParams.update({'font.family':font,'axes.unicode_minus':False,'path.simplify':False,'font.size':11})
colors=['#1163AF','#D65312']
ink,muted,teal='#102F46','#476273','#00786C'
def text(x,y,s,size=12,c=ink,bold=False,ha='left'):
    fig.text(x,y,s,fontsize=size,color=c,va='center',ha=ha,weight='bold' if bold else 'normal')
def chart(x,y,w,h,xlim,ylim,ticks):
    ax=fig.add_axes([x,y,w,h])
    ax.set_xlim(*xlim);ax.set_ylim(*ylim);ax.set_yticks(ticks)
    ax.set_axisbelow(True);ax.grid(color='#d9e4eb',lw=.7)
    ax.spines[:].set_visible(False);ax.tick_params(length=0,labelcolor=muted,labelsize=10,pad=4)
    return ax
import numpy as np
src=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'evidence/csv'
out=Path(sys.argv[2]) if len(sys.argv)>2 else src.parent/'plots'
out.mkdir(parents=True,exist_ok=True)
for num,case in enumerate(['65_65','0_65','100_50'],1):
    stem='2026-12-14_softstart_refactor_'+case
    r=np.genfromtxt(src/(stem+'.csv'),delimiter=',',names=True)
    log=np.loadtxt(src/(stem+'.log'),delimiter=',',skiprows=1)
    assert np.array_equal(log,np.column_stack([r[k] for k in r.dtype.names[1:]]))
    t=r['t_ms']/1000
    assert np.allclose(t,np.arange(len(t))/20)
    assert not np.any(r['fault_a']+r['fault_b'])
    cut=r['state']==1
    assert all(not r[k][cut].any() for k in ['pwm','pwm_b','integral','integral_b'])
    starts=np.flatnonzero(np.diff(r['state'])==-1)+1
    print(case,len(r),t[-1],t[starts],t[np.flatnonzero(np.diff(r['state'])==1)+1],sum(cut))
    for j in np.flatnonzero(np.diff(r['state'])==1)+1:
        assert max(r['raw12v'][j-1:j+1])<500
    marks=[]
    for i in starts:
        assert min(r['raw12v'][i-2:i+1])>2400
        pair=[]
        for z in ('','_b'):
            v,p,h=[r[k+z][i:i+200] for k in ('actual','pwm','integral')]
            target=r['target'+z][i]
            if target==0:
                end=i+np.argmax(r['target'][i:]!=0)
                assert end>i and not any(np.any(r[k][i:end]) for k in ('actual','pwm','integral'))
                pair.append(None)
                continue
            j=next(j for j in range(2,len(v)) if min(v[j-2:j+1])>=target*.7)
            rpm=round(v[j]*13/12)*12/13
            I=(target*12.7-20*(target-rpm))/.45
            assert np.all(p[:j+1]==int(target*12.7)) and not np.any(h[:j]) and h[j]==int(I)
            print(case,t[i],z,j*50,h[j],p[j+1])
            pair.append(j)
        marks.append(pair)
    for z in ('','_b'):
        v=r['actual'+z][-200:]
        print(v.mean(),v.std(),v.min(),v.max())

    fig=plt.figure(figsize=(16,10))
    text(.046,.954,f'STM32F407    /    软启动回归     •     0{num} / 03',12,teal,True)
    text(.956,.954,f'2026-12-14     /     {len(r):,} 帧     /     {t[-1]:.2f} s',12,muted,False,'right')
    text(.046,.9,['双轴同速恢复   ·   65 / 65 RPM','零目标轴保持停止   ·   0 / 65 RPM','双轴异速恢复   ·   100 / 50 RPM'][num-1],23,ink,True)
    text(.046,.848,['三次恢复中，A 轴均在第 200 ms 交接，B 轴均在第 250 ms 交接。','两次恢复时 A 轴的输出和积分均为零。50.40 s 重新设定目标后，A 轴由 PI 起转。','两次恢复均以 A 轴 CCR 1270、B 轴 CCR 635 起转。交接帧仍保持固定输出。'][num-1],13,muted)
    for n,(c,label) in enumerate(zip(colors,['A 轴','B 轴'])):
        x=.715+n*.085
        fig.add_artist(Line2D([x,x+.022],[.9]*2,color=c,lw=2.7))
        text(x+.027,.9,label,12)
    text(.887,.9,'灰区  断电',11,muted)
    peak=120 if num==3 else 80
    ax=chart(.088,.646,.86,.151,(0,t[-1]),(-6,peak),np.linspace(0,peak,5))
    for start,end in zip(np.flatnonzero(np.diff(np.r_[0,cut.astype(int)])==1),starts):
        ax.axvspan(t[start],t[end],color='#dce5eb',zorder=0)
        ax.axvline(t[end],color=teal,ls=':',lw=1.1)
        ax.text(t[end],peak*.9,f' {t[end]:.2f} s',c=teal,fontsize=10,weight='bold')
    for z,c in zip(('','_b'),colors):
        ax.plot(t,r['actual'+z],c=c,lw=1.45)
        ax.step(t,r['target'+z],where='post',c=c,ls='--',lw=1)
    ax.set_ylabel('转速 / RPM',color=muted)
    text(.95,.603,'记录时间 / s',10,muted,False,'right')
    text(.046,.573,'恢复后前 500 ms',15,ink,True)
    text(.24,.573,'圆点标出连续第三帧达标时的读数，虚线为各轴目标的 70%。',11,muted)
    w=(.86-.052*(len(starts)-1))/len(starts)
    for n,i in enumerate(starts):
        left=.088+(w+.052)*n
        text(left+w/2,.526,f'第 {n+1} 次恢复    /    {t[i]:.2f} s',12,teal,True,'center')
        for line,(key,unit,top) in enumerate([('actual','转速 / RPM',peak),('pwm','PWM / CCR',1500 if num==3 else 900),('integral','积分累计值',3000 if num==3 else 2000)]):
            ax=chart(left,.375-.144*line,w,.12,(-7,507),(-top*.09,top*1.03),[0,top/2,top])
            if n==0:ax.set_ylabel(unit,color=muted)
            ax.set_xticks(range(0,501,100))
            if line<2:ax.tick_params(labelbottom=False)
            for z,c,j in zip(('','_b'),colors,marks[n]):
                v=r[key+z][i:i+11]
                if line==0 and j is not None:
                    ax.axhline(r['target'+z][i]*.7,color=c,ls='--',lw=1)
                ax.plot(np.arange(11)*50,v,color=c,lw=1.9,drawstyle='default' if not line else 'steps-post')
                if j is not None:
                    ax.scatter(j*50,v[j],color=c,s=55,edgecolors='white',zorder=5)
    text(.52,.042,'相对恢复时间 / ms',11,muted,False,'center')
    text(.046,.02,'时间按 50 ms / 帧估算。上图虚线为目标转速，两轴重合时曲线会互相覆盖。',10,muted)
    text(.956,.02,stem+'.csv',10,muted,False,'right')
    fig.savefig(out/(stem+'.png'),dpi=150)
    plt.close(fig)

