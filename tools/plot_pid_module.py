"""复核 2026-12-14 三组固定记录。用法见 docs/tests/2026-12-14_pid_module.md。"""
if not __debug__:
    raise RuntimeError("请关闭 -O，校验需要 assert")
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
for num,case in enumerate(['step','reset','cut_recover'],1):
    stem='2026-12-14_pid_module_'+case
    r=np.genfromtxt(src/(stem+'.csv'),delimiter=',',names=True)
    log=np.loadtxt(src/(stem+'.log'),delimiter=',',skiprows=1)
    assert np.array_equal(log,np.column_stack([r[k] for k in r.dtype.names[1:]]))
    t=r['t_ms']/1000
    assert np.allclose(t,np.arange(len(t))/20)
    assert not np.any(r['fault_a']+r['fault_b'])
    cut=r['state']==1
    assert all(not r[k][cut].any() for k in ['pwm','pwm_b','integral','integral_b'])
    assert len(t) == [1862,2038,1217][num-1]
    assert np.isfinite(log).all() and np.isin(r['state'], [0,1]).all()
    targets = np.column_stack((r['target'], r['target_b']))
    events = np.r_[0, np.flatnonzero(np.any(np.diff(targets, axis=0), axis=1))+1]
    axes = ('','_b')
    print(case, len(t), 'frames; last 200 means:', *[r['actual'+z][-200:].mean() for z in axes])
    if num < 3:
        assert not cut.any()
        if num == 1:
            assert targets[events].tolist() == [[65,65],[100,65],[100,50],[65,50],[65,65]]
            for i,end in zip(events[1:], list(events[2:])+[len(t)]):
                k = int(targets[i,1] != targets[i-1,1])
                d = targets[i,k]-targets[i-1,k]
                v = r['actual'+axes[k]][i:end]
                good = (v-targets[i,k])*np.sign(d) >= -abs(d)*.1-1e-6
                first = np.flatnonzero(np.convolve(good,np.ones(10),'valid')==10)[0]
                other = r['actual'+axes[1-k]]
                print(t[i], 'T90 (s)', first/20, 'other delta', other[i:i+20].mean()-other[i-20:i].mean())
        else:
            assert targets[events].tolist() == [[65,65],[0,65],[65,65],[65,0],[65,65],[0,0],[65,0],[65,65]]
            for k,z in enumerate(axes):
                p,h,v = (r[key+z] for key in ('pwm','integral','actual'))
                for i in np.flatnonzero(np.diff(targets[:,k])<0)+1:
                    end = i + np.flatnonzero(targets[i:,k]>0)[0]
                    start = i + int(k==0 and i==events[1])
                    assert not p[start:end].any() and not h[start:end].any()
                    j = end + np.flatnonzero(p[end:]>0)[0]
                    assert j==end+1 and (p[j],h[j])==(1329,65)
                    print(t[i], 'first zero RPM (s)',np.flatnonzero(v[i:end]==0)[0]/20,'restart',t[j])
    else:
        assert np.all(targets==[100,50]) and cut.sum()==193
        assert np.array_equal(t[np.flatnonzero(np.diff(r['state']))+1],[6.1,11.2,31.3,35.85])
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
            j=next(j for j in range(2,len(v)) if min(v[j-2:j+1])>=target*.7)
            rpm=round(v[j]*13/12)*12/13
            I=(target*12.7-20*(target-rpm))/.45
            assert np.all(p[:j+1]==int(target*12.7)) and not np.any(h[:j]) and h[j]==int(I)
            print(case,t[i],z,j*50,h[j],p[j+1])
            # 1300 计数/圈、50 ms/帧。由一位小数遥测恢复计数，再复算下一帧。
            err = target-round(v[j+1]*13/12)*12/13
            assert j == (4 if not z else 5)
            assert int(I+err)==h[j+1] and int(20*err+.45*(I+err))==p[j+1]
            print('preload',I,'next',h[j+1],p[j+1],'10s peak',v.max())
            pair.append(j)
        marks.append(pair)
    for z in ('','_b'):
        v=r['actual'+z][-200:]
        print(v.mean(),v.std(),v.min(),v.max())

    fig=plt.figure(figsize=(16,10))
    text(.046,.954,f'STM32F407    /    PID 模块回归     •     0{num} / 03',12,teal,True)
    text(.956,.954,f'2026-12-14     /     {len(r):,} 帧     /     {t[-1]:.2f} s',12,muted,False,'right')
    text(.046,.9,['双轴独立调速   ·   四次阶跃','零目标停机、单轴复位与全局复位','双轴异速恢复   ·   100 / 50 RPM'][num-1],23,ink,True)
    text(.046,.848,['每次只修改一轴目标。竖线标出目标变化，转速图虚线表示目标值。','A 轴零目标、B 轴复位、全局复位后分轴起转。四次起转首个非零 CCR 均为 1329。','两次恢复均以 A 轴 CCR 1270、B 轴 CCR 635 起转。交接帧仍保持固定输出。'][num-1],13,muted)
    for n,(c,label) in enumerate(zip(colors,['A 轴','B 轴'])):
        x=.715+n*.085
        fig.add_artist(Line2D([x,x+.022],[.9]*2,color=c,lw=2.7))
        text(x+.027,.9,label,12)
    if num < 3:
        labels = ['A 100','B 50','A 65','B 65'] if num==1 else ['A 停','A 65','B 复位','B 65','全局复位','A 65','B 65']
        for line,(key,label,top) in enumerate([('actual','转速 / RPM',120 if num==1 else 80),('pwm','PWM / CCR',2000),('integral','积分累计值',3200 if num==1 else 2200)]):
            ax=chart(.088,.59-line*.245,.86,.185,(0,t[-1]),(-.06*top,top),np.linspace(0,top,5))
            ax.set_ylabel(label,color=muted)
            for i,name in zip(events[1:],labels):
                ax.axvline(t[i],color=teal,lw=.9,ls=':')
                if line==0:
                    ax.text(t[i],top*1.05,name,ha='center',color=teal,fontsize=10)
            for z,c in zip(axes,colors):
                ax.plot(t,r[key+z],color=c,lw=1.15,drawstyle='steps-post' if line else 'default')
                if not line:
                    ax.step(t,r['target'+z],where='post',color=c,ls='--',lw=1.3)
        text(.52,.055,'记录时间 / s',11,muted,False,'center')
        text(.046,.02,'时间按 50 ms / 帧估算。两轴重合时曲线会互相覆盖。',10,muted)
        text(.956,.02,stem+'.csv',10,muted,False,'right')
        fig.savefig(out/(stem+'.png'),dpi=150)
        plt.close(fig)
        continue
    text(.887,.9,'灰区  断电',11,muted)
    peak=120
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
        for line,(key,unit,top) in enumerate([('actual','转速 / RPM',peak),('pwm','PWM / CCR',1500),('integral','积分累计值',3000)]):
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



