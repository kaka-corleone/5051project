"""Vector figures for the course report."""
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import FancyBboxPatch
import numpy as np
root=Path(__file__).resolve().parent
ink='#172d43'
teal='#006f64'
amber='#aa440f'
slate='#507395'
mpl.rcParams.update({'font.family':'DejaVu Sans','font.size':8.8,'text.color':ink,'axes.labelcolor':ink,'xtick.color':ink,'ytick.color':ink,'pdf.fonttype':42})
def draw(stats,imgs,correct):
    fig=plt.figure(figsize=(6.55,2.42))
    a=fig.add_axes([0,0,1,1],xlim=(0,100),ylim=(0,40));a.axis('off')
    def box(x,y,w,h,tit,desc,col=ink,bg='#eff3f7'):
        a.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=.2,rounding_size=1',fc=bg,ec='none'))
        a.text(x+1.6,y+h-1.5,tit,va='top',weight='bold',color=col,fontsize=8.5)
        a.text(x+1.6,y+h-5,desc,va='top',fontsize=8.2,linespacing=1.22)
    def arrow(x,y,X,Y):
        a.annotate('',(X,Y),(x,y),arrowprops=dict(arrowstyle='-|>',lw=1,color=slate,shrinkA=0,shrinkB=0))
    a.text(0,38,'OFFLINE    /    One video',weight='bold')
    a.text(36,38,'ONLINE    /    One question with four options',weight='bold')
    box(.3,22,30,13,'Visual memory','Cluster frames. Caption\nevents and 30 s clips.')
    box(.3,7,30,13,'Speech index (ASR)','Time-stamp dialogue.\nRank 30 s windows.',teal,'#e3f3ee')
    box(36,22,29,13,'Read and localize','Try event memory.\nInspect a relevant clip.')
    box(36,7,29,13,'Revisit if needed','Read up to 8 frames.\nKeep the latest 16.')
    box(71,22,28.7,13,'Return an option','Stop if confident or\ntake a final fallback.')
    box(71,7,28.7,13,'FrameRouter (FR)','Cap new timestamps\nat 4, 8 or 16 per query.',amber,'#fff0e4')
    for e in [(30.6,28.5,35.7,28.5),(30.6,15,35.7,23),(65.4,28.5,70.7,28.5),(46,21.8,46,20.2),(55,20.2,55,21.8),(70.7,13,65.4,13)]:arrow(*e)
    a.text(.3,2,'ASR can change the decision to revisit.',color=teal,weight='bold',fontsize=8.3)
    a.text(51,2,'FR caps distinct frames per question.',color=amber,weight='bold',fontsize=8.3)
    fig.savefig(root/'pipeline.pdf');plt.close(fig)
    fig,ax=plt.subplots(1,2,figsize=(6.6,2.18),gridspec_kw={'width_ratios':[1.2,1]})
    fig.subplots_adjust(left=.143,right=.992,top=.79,bottom=.23,wspace=.55)
    for a in ax:
        a.spines[:].set_visible(False);a.tick_params(length=0,pad=3,labelsize=8.3);a.set_axisbelow(True)
    a,b=ax
    a.set_title('A   Accuracy change (points)',loc='left',weight='bold',fontsize=9.5,pad=10)
    a.axvline(0,color='#acb9c5',lw=1)
    sub=[t for t in stats if t[0] in ['All','New'] and (t[1],t[2]) in [(0,1),(1,3)]]
    for y,idx in enumerate([3,1,2,0]):
        name,i,j,d,lo,hi=sub[idx];color=teal if i==0 else amber
        a.plot([lo,hi],[y,y],lw=2,c=color)
        a.scatter(d,y,s=27,color=color,zorder=3)
        a.text(hi+.45,y,f'{d:+.1f}' if d else '0.0',va='center',fontsize=8,color=color,weight='bold')
    a.set(xlim=(-2.5,13.4),ylim=(-.5,3.5),xticks=[0,5,10],yticks=range(4),yticklabels=['FR, new','FR, all','ASR, new','ASR, all'])
    a.set_xlabel('Paired 95% bootstrap intervals',fontsize=8)
    b.set_title('B   Image submissions',loc='left',weight='bold',fontsize=9.5,pad=10)
    for y,i in enumerate([3,1,2,0]):
        v=imgs[:,i].sum()
        b.barh(y,v,height=.54,color=[slate,teal,slate,teal][i])
        b.text(v+65,y,f'{v:,}',va='center',fontsize=8.2)
    b.set(yticks=range(4),yticklabels=['ASR + FR','ASR','FR','Visual'],xticks=[0,1500,3000],xlim=(0,4650),ylim=(-.5,3.5))
    b.set_xlabel('Total over 300 questions',fontsize=8)
    fig.savefig(root/'contrasts.pdf');plt.close(fig)
