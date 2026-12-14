from pathlib import Path
"""从项目根目录运行 python tools/plot_zero_target.py。仅用于 2026-12-14 两组日志。"""
import numpy as np, sys
src=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'evidence/csv'
out=Path(sys.argv[2]) if len(sys.argv)>2 else src.parent/'plots'
out.mkdir(exist_ok=True, parents=True)
data=[]; stops=[]
for tag in ('before','after'):
    p=src/('2026-12-14_zero_target_'+tag)
    r=np.genfromtxt(p.with_suffix('.csv'),delimiter=',',names=True)
    log=np.loadtxt(p.with_suffix('.log'),delimiter=',',skiprows=1)
    assert np.array_equal(log,np.column_stack([r[k] for k in r.dtype.names[1:]]))
    assert np.array_equal(r['t_ms'],np.arange(len(r))*50)
    assert not np.any([r[k] for k in ['fault_a','fault_b','state']])
    data.append(r); events=[]
    for suffix in ('','_b'):
        target=r['target'+suffix]
        edges=np.flatnonzero(np.diff(target))+1
        assert list(target[edges])==[0,50 if suffix else 65,0]
        for j,end in [(edges[0],edges[1]),(edges[2],len(r))]:
            v,pwm,integ=[r[k+suffix][j:end] for k in ('actual','pwm','integral')]
            zero=np.flatnonzero(v!=0)[-1]+1
            assert zero<len(v)
            events.append((j,end,suffix,zero))
    stops.append(events)

import matplotlib as mpl
mpl.use('Agg')
from matplotlib import font_manager as fm
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
font=next(f for f in ('Microsoft YaHei','Noto Sans CJK SC','SimHei','Source Han Sans SC') if f in fm.get_font_names())
mpl.rcParams.update({'font.family':font,'axes.unicode_minus':False,'font.size':12,'path.simplify':False})
colors=['#b84b16','#086bb0']
ink,muted,teal='#112f42','#486276','#00786c'
def label(x,y,text,size=12,c=ink,bold=False,ha='left'):
    fig.text(x,y,text,fontsize=size,color=c,weight='bold' if bold else 'normal',va='center',ha=ha)
def header(n,title,sub):
    label(.05,.952,'STM32F407     /     零目标停车回归      •      2026-12-14',12,teal,True)
    label(.95,.952,f'0{n}   /   02',12,muted,True,'right')
    label(.05,.892,title,24,ink,True)
    label(.05,.841,sub,13,muted)
    for i,(txt,col) in enumerate(zip(('修复前','修复后'),colors)):
        x=.743+i*.115
        fig.add_artist(Line2D([x,x+.037],[.891,.891],color=col,lw=3))
        label(x+.046,.891,txt,13,col,True)
def axes(x,y,h,lim,yt,xt):
    ax=fig.add_axes([x,y,.386,h])
    ax.set_axisbelow(True); ax.grid(color='#dae5ea',lw=.7)
    ax.set_xticks(xt);ax.set_yticks(yt);ax.set_xlim(*lim);ax.set_ylim(-yt[-1]*.065,yt[-1]*1.05)
    ax.spines[:].set_visible(False);ax.tick_params(colors=muted,length=0,labelsize=10.5,pad=5)
    ax.axvline(0,lw=1.3,ls='--',color='#657b86')
    return ax
def curve(ax,e,k,npre=10,npost=220,step=False):
    for i,r in enumerate(data):
        j,end,z,q=stops[i][e]
        x=np.arange(-npre,min(npost+1,end-j))
        ax.plot(x/20,r[k+z][j+x],color=colors[i],lw=1.6 if not i else 2.1,drawstyle='steps-post' if step else 'default')
def save(name):
    fig.savefig(out/('2026-12-14_zero_target_'+name+'.png'),dpi=160,facecolor='white')
    plt.close(fig)
fig=plt.figure(figsize=(16,10))
header(1,'目标归零后，四次停车的速度反馈对比','各段以首次记录目标为 0 的帧对齐。圆点标出反馈转速从该帧起保持为 0 的位置，直到本段结束。')
for e in range(4):
    x=.083+.475*(e%2);y=.51-.356*(e//2)
    j,end,z,q=stops[0][e]
    label(x,y+.276,('B' if z else 'A')+' 轴  ·  第'+('二' if e%2 else '一')+'次停车',15,ink,True)
    label(x+.386,y+.276,f"{int(data[0]['target'+z][j-1])} → 0 RPM",12,muted,False,'right')
    ax=axes(x,y,.234,(-.5,10.4),[0,20,40,60,80],range(0,11,2))
    ax.set_ylabel('RPM',color=muted,fontsize=11)
    curve(ax,e,'actual')
    for i,col in enumerate(colors):
        sec=stops[i][e][3]/20
        ax.scatter(sec,0,s=53,color=col,edgecolor='white',zorder=5)
        ax.annotate(f'{sec:.2f} s',(sec,0),xytext=((-3 if i==0 else 6),68 if i else 20),textcoords='offset points',ha='right' if not i else 'left',color=col,fontsize=12,weight='bold',bbox=dict(fc='white',ec='none',alpha=.92,pad=1))
label(.513,.091,'相对时间 / s',12,muted,False,'center')
label(.05,.042,'原始遥测，未平滑。每帧按 50 ms 估算，零反馈不代表轴已完全静止。曲线截止于窗口末端、下一条调速命令或录制结束。',11,muted)
save('speed_compare')
fig=plt.figure(figsize=(16,10))
header(2,'停车后的 PWM 与积分变化','第二次停车局部放大。两轴均在目标归零后的下一帧清除 PWM 和积分，随后保持为 0。')
for c,e in enumerate([1,3]):
    x=.091+.471*c
    label(x,.775,['A 轴   /   65 → 0 RPM','B 轴   /   50 → 0 RPM'][c],15,ink,True)
    j,end,z,q=stops[0][e]
    label(x+.386,.775,'修复前末帧   CCR %d   ·   积分 %d'%(data[0]['pwm'+z][end-1],data[0]['integral'+z][end-1]),11,colors[0],False,'right')
    for row,(k,unit,ticks) in enumerate([('pwm','PWM / CCR',[0,300,600,900]),('integral','积分累计值',[0,500,1000,1500,2000]),('actual','转速 / RPM',[0,20,40,60,80])]):
        y=.563-.222*row
        ax=axes(x,y,.172,(-.1,.6),ticks,[-.1,0,.1,.2,.3,.4,.5,.6])
        ax.set_ylabel(unit,color=muted,fontsize=11)
        ax.axvline(.05,color=colors[1],ls=':',lw=1.3)
        curve(ax,e,k,2,12,row!=2)
        for i in (0,1):
            j,end,z,q=stops[i][e]
            ax.scatter(np.arange(13)/20,data[i][k+z][j:j+13],color=colors[i],s=16,zorder=4)
label(.511,.067,'相对时间 / s',12,muted,False,'center')
label(.05,.029,'灰虚线为目标首次归零帧，蓝点线为下一帧（+0.05 s）。时间由采样序号估算，未测量串口命令到控制器动作的实际延迟。',11,muted)
save('output_detail')

