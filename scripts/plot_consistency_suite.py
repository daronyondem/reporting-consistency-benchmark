"""Plot all four configurations and every repetition from the audited suite analysis."""

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
ORDER=['sf_transaction','ch_direct','ch_publication','sf_independent']
LABELS=['Snowflake\ntransaction','ClickHouse\ndirect','ClickHouse\npublication','Snowflake\nindependent\ncontrol']
COLORS=['#1678a5','#b87b00','#744da9','#6c7885']


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,default=ROOT/'results/consistency-suite/analysis-v1.json')
    parser.add_argument('--output-dir',type=Path,default=ROOT/'docs/figures')
    args=parser.parse_args()
    data=json.loads(args.input.read_text())
    out=args.output_dir;out.mkdir(exist_ok=True)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,
                         'axes.spines.top':False,'axes.spines.right':False})
    fig,(ax,heat)=plt.subplots(1,2,figsize=(13.8,6),gridspec_kw={'width_ratios':[1,1.6]})
    values=[100*data['modes'][m]['overall']['incorrect_fraction_of_returned'] for m in ORDER]
    ax.bar(range(4),values,color=COLORS,alpha=.8,width=.6)
    for i,m in enumerate(ORDER):
        reps=[100*v for v in data['modes'][m]['per_run_error_fraction']]
        ax.scatter([i-.13,i,i+.13],reps,color='#1d2733',s=24,zorder=3)
        ax.annotate(f'{values[i]:.2f}%',(i,max([values[i]]+reps)),xytext=(0,9),
                    textcoords='offset points',ha='center',fontweight='bold')
    ax.set(xticks=range(4),xticklabels=LABELS,ylabel='Incorrect returned reports (%)',
           title='Whole-run rate; dots show repetitions',ylim=(0,max(values+[.5])*1.35))
    ax.tick_params(axis='x',labelsize=9)
    ax.grid(axis='y',alpha=.2)
    phases=['baseline','normal_updates','failed_attempt','retry_and_after','later_update']
    matrix=np.array([[100*data['modes'][m]['phases'][p]['incorrect_fraction_of_returned']
                      for p in phases] for m in ORDER])
    heat.imshow(matrix,cmap='YlOrRd',vmin=0,vmax=100,aspect='auto')
    heat.set(xticks=range(5),xticklabels=['Baseline\n0–60 s','Normal updates\n60–180 s',
             'Failed step\n180–190 s','Retry / after\n190–240 s','Later update\n240–300 s'],
             yticks=range(4),yticklabels=[s.replace('\n',' ') for s in LABELS],
             title='Error rate within each scheduled phase (%)')
    heat.tick_params(axis='x',labelsize=9)
    for i in range(4):
        for j in range(5):
            heat.text(j,i,f'{matrix[i,j]:.1f}',ha='center',va='center',
                      color='white' if matrix[i,j]>=60 else '#222222',fontweight='bold')
    fig.suptitle('Do reports stay correct when a two-table refresh fails?',
                 x=.025,ha='left',fontsize=16,fontweight='bold')
    fig.text(.025,.10,'3 × 5 minutes per configuration · 1,800 offered reports each · identical failed-batch retry',fontsize=10)
    fig.text(.025,.04,'One failure deliberately injected per run. These are workload-specific observations, not production error probabilities.\n'
             'A report is incorrect if any returned row violates the complete-state contract. Query errors/drops are reported separately.',fontsize=9,color='#444444')
    fig.tight_layout(rect=(.015,.18,.99,.90),w_pad=3)
    for ext in ('png','svg'):fig.savefig(out/f'consistency-errors-v1.{ext}',dpi=180)
    plt.close(fig)

    fig,axes=plt.subplots(1,2,figsize=(12.8,5.5))
    for ax,key,title in zip(axes,['per_run_p50_seconds','per_run_p95_seconds'],
                            ['Typical response (median)','Slower response (p95)']):
        for i,m in enumerate(ORDER):
            vals=[v*1000 for v in data['modes'][m][key]]
            ax.plot([1+(i-1.5)*.025,2+(i-1.5)*.025,3+(i-1.5)*.025],vals,
                    marker='o',color=COLORS[i],label=LABELS[i].replace('\n',' '),linewidth=1.4)
        ax.set(title=title,xlabel='Repetition',ylabel='Client response (ms)',xticks=[1,2,3],ylim=(0,None))
        ax.grid(axis='y',alpha=.2)
    handles,names=axes[0].get_legend_handles_labels()
    fig.legend(handles,names,loc='upper center',bbox_to_anchor=(.5,.91),ncol=2,frameon=False)
    fig.suptitle('Response time with and without publication coordination',
                 x=.035,ha='left',fontsize=15,fontweight='bold')
    fig.text(.035,.08,'Read these timings alongside correctness: a fast incorrect report fails the business requirement.',fontsize=10)
    fig.text(.035,.03,'Warm data, result caches off · Washington client → AWS us-east-1 · whole application paths; not engine-only latency',fontsize=9,color='#444444')
    fig.tight_layout(rect=(.015,.15,.99,.78),w_pad=3)
    for ext in ('png','svg'):fig.savefig(out/f'consistency-latency-v1.{ext}',dpi=180)
    (ROOT/'results/consistency-suite/plot-environment.json').write_text(json.dumps(
        {'matplotlib':matplotlib.__version__,'numpy':np.__version__,
         'environment':'Existing isolated .bootstrap/plotting; benchmark runtime lock unchanged'},indent=2)+'\n')
    print('Created consistency-errors-v1 and consistency-latency-v1 figures')


if __name__=='__main__':main()
